import os
import tempfile

os.environ["TOLLGUARD_DB"] = os.path.join(tempfile.mkdtemp(), "reviews.sqlite3")

from fastapi.testclient import TestClient  # noqa: E402

from backend.app.main import app  # noqa: E402

c = TestClient(app)


def test_stats():
    d = c.get("/api/stats").json()
    assert d["plazas"] == 1325 and d["panel_months"] == 57
    assert d["latest_month"] == "2026-09-01" and d["leads_latest"] > 0


def test_queue_sorted_and_counts_match():
    counts = c.get("/api/queue/counts").json()
    d = c.get("/api/queue?label=lead&sort=exposure&limit=10").json()
    assert d["total"] == counts["lead"]
    exp = [r["exposure_rs"] for r in d["rows"]]
    assert exp == sorted(exp, reverse=True) and exp[0] > 0
    assert all(r["label"] == "lead" for r in d["rows"])


def test_case_amounts_add_up():
    top = c.get("/api/queue?label=lead&sort=exposure&limit=1").json()["rows"][0]
    d = c.get(f"/api/plazas/{top['plaza_id']}/case/{top['month'][:7]}").json()
    a = d["amounts"]
    assert a["unexplained_rs"] <= a["observed_rs"]
    assert abs(sum(x["gap_rs"] for x in d["classes"]) - top["exposure_rs"]) < top["exposure_rs"] * 1e-3
    assert d["flagged"] and len(d["priority_parts"]) == 4


def test_review_roundtrip_and_validation():
    top = c.get("/api/queue?label=lead&limit=1").json()["rows"][0]
    url = f"/api/reviews/{top['plaza_id']}/{top['month'][:7]}"
    assert c.put(url, json={"outcome": "confirmed_discrepancy"}).status_code == 422
    r = c.put(url, json={"outcome": "confirmed_discrepancy", "confirmed_loss_rs": 50000, "note": "lane logs"})
    assert r.status_code == 200 and r.json()["confirmed_loss_rs"] == 50000
    case = c.get(f"/api/plazas/{top['plaza_id']}/case/{top['month'][:7]}").json()
    assert case["amounts"]["confirmed_rs"] == 50000
    assert c.get("/api/reviews").json()["counts"]["confirmed_discrepancy"] == 1


def test_errors_are_plain():
    assert c.get("/api/plazas/NOPE").status_code == 404
    assert "No scored data" in c.get("/api/queue?month=2019-01").json()["detail"]


def test_outage_case_is_fully_explained():
    d = c.get("/api/queue?label=outage&limit=1").json()["rows"]
    if d:
        case = c.get(f"/api/plazas/{d[0]['plaza_id']}/case/{d[0]['month'][:7]}").json()
        assert case["amounts"]["unexplained_rs"] == 0
