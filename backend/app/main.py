"""TollGuard AI API: ranked audit queue, plaza drill-down, evidence case files and auditor decisions.

Run (from the project root):  .venv/bin/uvicorn backend.app.main:app --reload --port 8000
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Literal

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, model_validator

from . import reviews
from .store import CLASSES, WEIGHTS, Z, store

from contextlib import asynccontextmanager


@asynccontextmanager
async def lifespan(_app):
    store()  # load parquet + derived tables once, before the first request
    yield


app = FastAPI(title="TollGuard AI", version="0.1.0", lifespan=lifespan)

LABELS = ["lead", "regional", "outage", "normal"]
SORTS = {"priority": ("priority", False), "exposure": ("gap_cr", False), "z": ("z_min", True), "name": ("name", True)}


# ---------- helpers ----------
def clean(v):
    """JSON-safe scalar: NaN/NaT -> None, numpy -> python, timestamps -> YYYY-MM-DD."""
    if v is None or v is pd.NaT:
        return None
    if isinstance(v, pd.Timestamp):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, (np.floating, float)):
        return None if math.isnan(v) else round(float(v), 4)
    if isinstance(v, np.integer):
        return int(v)
    if isinstance(v, np.bool_):
        return bool(v)
    return v


def records(df: pd.DataFrame, cols: list[str] | None = None) -> list[dict]:
    df = df if cols is None else df[cols]
    return [{k: clean(v) for k, v in row.items()} for row in df.to_dict("records")]


def month_ts(month: str | None) -> pd.Timestamp:
    s = store()
    if not month:
        return s.months[-1]
    try:
        m = pd.Timestamp(month[:7] + "-01")
    except ValueError:
        raise HTTPException(400, f"Month '{month}' is not in YYYY-MM form.")
    if m not in s.months:
        raise HTTPException(404, f"No scored data for {month}. Scored months run {s.months[0]:%b %Y} to {s.months[-1]:%b %Y}.")
    return m


def plaza_row(plaza_id: str) -> dict:
    p = store().plazas
    hit = p[p.plaza_id == plaza_id]
    if hit.empty:
        raise HTTPException(404, f"No toll plaza with ID {plaza_id}.")
    return records(hit)[0]


def review_map() -> dict[tuple[str, str], dict]:
    return {(r["plaza_id"], r["month"]): r for r in reviews.all_reviews()}


# ---------- overview ----------
@app.get("/api/stats")
def stats():
    s = store()
    m = s.months[-1]
    cur = s.ranked[s.ranked.month == m]
    leads = cur[cur.label == "lead"]
    return {
        "plazas": len(s.plazas),
        "panel_rows": len(s.panel),
        "panel_months": int(s.panel.month.nunique()),
        "panel_from": clean(s.panel.month.min()), "panel_to": clean(s.panel.month.max()),
        "scored_from": clean(s.months[0]), "latest_month": clean(m),
        "scored_latest": len(cur),
        "leads_latest": len(leads),
        "regional_latest": int((cur.label == "regional").sum()),
        "outages_latest": int((cur.label == "outage").sum()),
        "exposure_latest_rs": float(leads.gap_cr.sum() * 1e7),
        "reviewed": len(reviews.all_reviews()),
        "threshold_z": Z,
    }


@app.get("/api/months")
def months():
    r = store().ranked
    t = r.pivot_table(index="month", columns="label", values="plaza_id", aggfunc="count").fillna(0).astype(int)
    exp = r[r.label == "lead"].groupby("month").gap_cr.sum() * 1e7
    out = []
    for m, row in t.iterrows():
        out.append({"month": clean(m), **{k: int(row.get(k, 0)) for k in LABELS}, "exposure_rs": clean(exp.get(m, 0.0))})
    return out


# ---------- audit queue ----------
def _queue_frame(month, q, ro, project):
    r = store().ranked
    w = r[r.month == month_ts(month)]
    if q:
        ql = q.lower()
        w = w[w.name.str.lower().str.contains(ql, regex=False) | w.piu.str.lower().str.contains(ql, regex=False)
              | (w.plaza_id.str.lower() == ql)]
    if ro:
        w = w[w.ro.str.lower() == ro.lower()]
    if project:
        w = w[w.project_type.fillna("").str.lower().str.contains(project.lower(), regex=False)]
    return w


@app.get("/api/queue/counts")
def queue_counts(month: str | None = None, q: str = "", ro: str = "", project: str = ""):
    w = _queue_frame(month, q, ro, project)
    c = w.label.value_counts()
    return {k: int(c.get(k, 0)) for k in LABELS} | {"all": len(w)}


@app.get("/api/queue")
def queue(month: str | None = None, label: Literal["lead", "regional", "outage", "normal", "all"] = "lead",
          q: str = "", ro: str = "", project: str = "",
          sort: Literal["priority", "exposure", "z", "name"] = "priority",
          limit: int = Query(25, ge=1, le=200), offset: int = Query(0, ge=0)):
    w = _queue_frame(month, q, ro, project)
    if label != "all":
        w = w[w.label == label]
    col, asc = SORTS[sort]
    w = w.sort_values([col, "gap_cr"], ascending=[asc, False], na_position="last")
    page = w.iloc[offset: offset + limit]
    rv = review_map()
    rows = records(page, ["plaza_id", "month", "name", "piu", "ro", "project_type", "label", "gap_cr", "z_min",
                          "vol_ratio", "flagged", "pass_data", "rank", "priority", "recurrence"])
    for row in rows:
        row["exposure_rs"] = (row.pop("gap_cr") or 0) * 1e7
        row["flagged"] = [c for c in (row["flagged"] or "").split(",") if c]
        row["review"] = (rv.get((row["plaza_id"], row["month"][:7])) or {}).get("outcome", "open")
    return {"total": len(w), "month": clean(month_ts(month)), "rows": rows}


@app.get("/api/regions")
def regions():
    p = store().plazas
    return sorted(p.ro.dropna().str.strip().str.title().unique())


# ---------- plazas ----------
@app.get("/api/plazas")
def plazas(q: str = "", limit: int = Query(25, ge=1, le=200), offset: int = Query(0, ge=0)):
    p = store().plazas
    if q:
        ql = q.lower()
        p = p[p.name.str.lower().str.contains(ql, regex=False) | p.piu.str.lower().str.contains(ql, regex=False)
              | p.aliases.str.lower().str.contains(ql, regex=False) | (p.plaza_id.str.lower() == ql)]
    p = p.sort_values("name")
    r = store().ranked
    hist = r[r.label == "lead"].groupby("plaza_id").size()
    page = p.iloc[offset: offset + limit]
    rows = records(page, ["plaza_id", "name", "piu", "ro", "project_type", "nh_no", "first_month", "last_month",
                          "n_months", "coord_quality", "mlff_from"])
    for row in rows:
        row["lead_months"] = int(hist.get(row["plaza_id"], 0))
    return {"total": len(p), "rows": rows}


@app.get("/api/plazas/{plaza_id}")
def plaza(plaza_id: str):
    s = store()
    d = plaza_row(plaza_id)
    nb = s.neighbours[s.neighbours.plaza_id == plaza_id].merge(
        s.plazas[["plaza_id", "name", "piu"]].rename(columns={"plaza_id": "neighbour_id"}), on="neighbour_id")
    d["neighbours"] = records(nb.sort_values("km"), ["neighbour_id", "name", "piu", "km"])
    d["rates"] = records(s.rates[s.rates.plaza_id == plaza_id], ["vehicle_class", "rate_single", "rate_effective"])
    h = s.ranked[s.ranked.plaza_id == plaza_id].sort_values("month", ascending=False)
    rv = review_map()
    d["history"] = records(h, ["month", "label", "gap_cr", "z_min", "flagged", "rank", "priority"])
    for row in d["history"]:
        row["exposure_rs"] = (row.pop("gap_cr") or 0) * 1e7
        row["flagged"] = [c for c in (row["flagged"] or "").split(",") if c]
        row["review"] = (rv.get((plaza_id, row["month"][:7])) or {}).get("outcome")
    return d


@app.get("/api/plazas/{plaza_id}/series")
def series(plaza_id: str, cls: str = "ALL"):
    """Monthly paid vehicles (actual) vs the forecaster's expected value and p10-p90 band."""
    s = store()
    plaza_row(plaza_id)
    if cls != "ALL" and cls not in CLASSES:
        raise HTTPException(400, f"Unknown vehicle class {cls}.")
    p = s.panel[s.panel.plaza_id == plaza_id]
    e = s.ev[s.ev.plaza_id == plaza_id]
    if cls != "ALL":
        p, e = p[p.vehicle_class == cls], e[e.vehicle_class == cls]
    a = p.groupby("month").agg(actual=("n", "sum"), amount=("amount", "sum"))
    # Sum of class quantiles is an approximation of the total's band; the UI says so.
    x = e.groupby("month").agg(expected=("expected", "sum"), low=("low", "sum"), high=("high", "sum"),
                               z_min=("z", "min"))
    out = a.join(x, how="left").reset_index()
    return {"class": cls, "approx_band": cls == "ALL", "rows": records(out)}


# ---------- case file ----------
NEXT_STEPS = {
    "lead": [
        "Pull lane-wise transaction logs for the flagged classes and month; compare with the IHMCL monthly total.",
        "Request ATCC / CCTV vehicle counts for a sample of days and compare with recorded FASTag trips.",
        "Check the exemption register: share of exempt and cash vehicles in the flagged classes.",
        "Ask the PIU about road works, diversions, lane closures or new bypasses that month.",
    ],
    "regional": [
        "Several plazas in this PIU dropped together: first look for a shared cause (diversion, flood, festival, road works).",
        "If no shared cause is found, treat each plaza in the cluster as a lead.",
    ],
    "outage": [
        "Confirm with the PIU whether the plaza was closed, collection suspended, or the data feed broke.",
        "Not a leakage lead unless collection continued while recorded traffic fell.",
    ],
}


def _mom(panel: pd.DataFrame, ids: list[str], m: pd.Timestamp, cls: str | None) -> pd.Series:
    """Ratio n(m) / n(m-1) per plaza, for one class or all classes."""
    w = panel[panel.plaza_id.isin(ids) & panel.month.isin([m, m - pd.DateOffset(months=1)])]
    if cls:
        w = w[w.vehicle_class == cls]
    t = w.pivot_table(index="plaza_id", columns="month", values="n", aggfunc="sum")
    prev = m - pd.DateOffset(months=1)
    if m not in t or prev not in t:
        return pd.Series(dtype=float)
    return (t[m] / t[prev].where(t[prev] > 0)).dropna()


@app.get("/api/plazas/{plaza_id}/case/{month}")
def case(plaza_id: str, month: str):
    s = store()
    info = plaza_row(plaza_id)
    m = month_ts(month)
    row = s.ranked[(s.ranked.plaza_id == plaza_id) & (s.ranked.month == m)]
    if row.empty:
        raise HTTPException(404, f"{info['name']} was not scored for {m:%b %Y} (too little history or no data).")
    r = records(row)[0]

    # evidence per vehicle class
    e = s.ev[(s.ev.plaza_id == plaza_id) & (s.ev.month == m)].copy()
    rates = s.rates[s.rates.plaza_id == plaza_id].set_index("vehicle_class").rate_single
    e["rate"] = e.vehicle_class.map(rates)
    # official rates are a FY 2026-27 snapshot: only compare from Apr 2026
    e["fee_ratio"] = (e.fee / e.rate) if m >= pd.Timestamp("2026-04-01") else np.nan
    nb_ids = s.neighbours[s.neighbours.plaza_id == plaza_id].neighbour_id.tolist()
    cls_rows = []
    for c in e.sort_values("vehicle_class", key=lambda v: v.map({k: i for i, k in enumerate(CLASSES)})).itertuples():
        own = _mom(s.panel, [plaza_id], m, c.vehicle_class)
        nbm = _mom(s.panel, nb_ids, m, c.vehicle_class)
        cls_rows.append({
            "vehicle_class": c.vehicle_class, "actual": clean(c.n), "expected": clean(c.expected),
            "low": clean(c.low), "high": clean(c.high), "z": clean(c.z), "flag": bool(c.flag),
            "pass_data": bool(c.pass_data), "usual_fee": clean(c.usual_fee), "fee": clean(c.fee),
            "rate": clean(c.rate), "fee_ratio": clean(c.fee_ratio), "gap_rs": clean(c.gap_rs),
            "gap_if_counted_rs": clean(max(c.expected - c.n, 0) * (c.usual_fee or 0)) if c.z < Z else 0.0,
            "own_mom": clean(own.iloc[0]) if len(own) else None,
            "neighbour_mom": clean(nbm.median()) if len(nbm) else None, "neighbour_n": int(len(nbm)),
        })

    # whole-plaza neighbour comparison
    own = _mom(s.panel, [plaza_id], m, None)
    nbm = _mom(s.panel, nb_ids, m, None)
    nb_tbl = s.neighbours[s.neighbours.plaza_id == plaza_id].merge(
        s.plazas[["plaza_id", "name"]].rename(columns={"plaza_id": "neighbour_id"}), on="neighbour_id")
    nb_tbl["mom"] = nb_tbl.neighbour_id.map(nbm)
    nb_lab = s.ranked[(s.ranked.month == m)].set_index("plaza_id").label
    nb_tbl["label"] = nb_tbl.neighbour_id.map(nb_lab)

    # three amounts (synopsis 4.1): observed / unexplained / confirmed
    rv = reviews.get(plaza_id, f"{m:%Y-%m}")
    observed = sum(c["gap_if_counted_rs"] for c in cls_rows)
    explained_rules = sum(c["gap_if_counted_rs"] for c in cls_rows if c["pass_data"])
    if r["label"] == "outage":
        explained_rules = observed
    explained_auditor = (rv or {}).get("explained_rs") or 0
    unexplained = max(observed - explained_rules - explained_auditor, 0)
    confirmed = (rv or {}).get("confirmed_loss_rs") if (rv or {}).get("outcome") == "confirmed_discrepancy" else None

    steps = list(NEXT_STEPS.get(r["label"], []))
    if any(c["pass_data"] for c in cls_rows):
        steps.append("Car series excluded: Annual Pass trips exceed 70% of car trips, which points to an IHMCL pass-file error.")
    if any(c["fee_ratio"] and not (0.5 <= c["fee_ratio"] <= 1.2) for c in cls_rows):
        steps.append("Fee per paid vehicle is far from the notified rate in at least one class: verify the rate notification and class mapping.")

    priority_parts = [
        {"name": "Financial exposure", "key": "exposure", "weight": WEIGHTS["exposure"], "value": r.get("p_exposure"),
         "rule": "Percentile of the Rs gap among this month's leads"},
        {"name": "Anomaly strength", "key": "strength", "weight": WEIGHTS["strength"], "value": r.get("p_strength"),
         "rule": "How far the lowest z-score is beyond -3 (capped at -10)"},
        {"name": "Recurrence", "key": "recurrence", "weight": WEIGHTS["recurrence"], "value": r.get("p_recurrence"),
         "rule": "Months flagged in the previous six"},
        {"name": "Evidence quality", "key": "evidence", "weight": WEIGHTS["evidence"], "value": r.get("p_evidence"),
         "rule": "Location precision and at least 3 neighbours to compare with"},
    ]
    return {
        "plaza": {k: info.get(k) for k in ["plaza_id", "name", "piu", "ro", "project_type", "nh_no", "lat", "lon",
                                          "coord_quality", "n_neighbours", "mlff_from", "aliases"]},
        "month": clean(m), "label": r["label"], "rank": r.get("rank"), "priority": r.get("priority"),
        "z_min": r["z_min"], "vol_ratio": r["vol_ratio"], "recurrence": r.get("recurrence"),
        "flagged": [c for c in (r["flagged"] or "").split(",") if c],
        "priority_parts": priority_parts,
        "amounts": {"observed_rs": observed, "explained_rules_rs": explained_rules,
                    "explained_auditor_rs": explained_auditor, "unexplained_rs": unexplained,
                    "confirmed_rs": confirmed},
        "classes": cls_rows,
        "neighbours": {"own_mom": clean(own.iloc[0]) if len(own) else None,
                       "median_mom": clean(nbm.median()) if len(nbm) else None,
                       "rows": records(nb_tbl.sort_values("km"), ["neighbour_id", "name", "km", "mom", "label"])},
        "next_steps": steps,
        "review": rv,
        "threshold_z": Z,
    }


# ---------- auditor decisions ----------
class ReviewIn(BaseModel):
    outcome: Literal["open", "in_review", "confirmed_discrepancy", "legitimate_exception", "data_quality", "inconclusive"]
    note: str = Field("", max_length=4000)
    confirmed_loss_rs: float | None = Field(None, ge=0)
    explained_rs: float | None = Field(None, ge=0)
    reviewer: str = Field("", max_length=120)

    @model_validator(mode="after")
    def loss_only_when_confirmed(self):
        if self.outcome != "confirmed_discrepancy":
            self.confirmed_loss_rs = None
        if self.outcome == "confirmed_discrepancy" and self.confirmed_loss_rs is None:
            raise ValueError("Enter the confirmed loss in rupees (0 if none was confirmed).")
        return self


@app.put("/api/reviews/{plaza_id}/{month}")
def save_review(plaza_id: str, month: str, body: ReviewIn):
    plaza_row(plaza_id)
    m = month_ts(month)
    return reviews.put(plaza_id, f"{m:%Y-%m}", body.model_dump())


@app.get("/api/reviews")
def list_reviews(outcome: str = ""):
    s = store()
    rows = reviews.all_reviews()
    if outcome:
        rows = [r for r in rows if r["outcome"] == outcome]
    names = s.plazas.set_index("plaza_id")[["name", "piu"]]
    r = s.ranked.set_index(["plaza_id", "month"])
    for row in rows:
        row["name"], row["piu"] = names.loc[row["plaza_id"]].tolist() if row["plaza_id"] in names.index else (row["plaza_id"], None)
        key = (row["plaza_id"], pd.Timestamp(row["month"] + "-01"))
        row["exposure_rs"] = float(r.gap_cr.get(key, 0) * 1e7) if key in r.index else None
        row["label"] = r.label.get(key) if key in r.index else None
    counts = {k: sum(1 for x in reviews.all_reviews() if x["outcome"] == k) for k in reviews.OUTCOMES}
    return {"rows": rows, "counts": counts, "outcomes": reviews.OUTCOMES}


# ---------- map ----------
@app.get("/api/map")
def map_points(month: str | None = None):
    r = store().ranked
    w = r[(r.month == month_ts(month)) & r.lat.notna()]
    return records(w, ["plaza_id", "name", "lat", "lon", "label", "gap_cr", "coord_quality"])


@app.get("/api/health")
def health():
    return {"ok": True}


# ---------- serve built frontend (npm run build) ----------
DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        f = DIST / path
        return FileResponse(f if path and f.is_file() else DIST / "index.html")
