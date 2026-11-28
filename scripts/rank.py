"""Turn forecaster scores into a monthly ranked list of plazas for auditors.

Each plaza-month gets one label:
  outage     - every class fell >80% vs last month: closure/suspension/data gap, not leakage (ops queue)
  pass_data  - Annual Pass trips >70% of car trips (99.9th pct is 0.64): IHMCL pass-file error; car excluded
  regional   - a lead, but 3+ leads in the same PIU that month: likely a shared event (Kanwar Yatra diversions,
               floods, road works) the neighbour model didn't fully cancel; lower priority
  lead       - at least one class with z < -3 after the above; ranked by Rs exposure
Rs exposure = (expected - actual vehicles) x the series' usual fee (median fee per paid vehicle, previous 12 months),
so a broken denominator in the current month can't inflate it.

Usage: python -I scripts/rank.py
Writes data/processed/ranked.parquet; prints the top leads for the latest months.
"""
import numpy as np
import pandas as pd

P = "data/processed/"
Z = -3.0


def main():
    s = pd.read_parquet(P + "scores.parquet")
    p = pd.read_parquet(P + "panel.parquet").sort_values(["plaza_id", "vehicle_class", "month"])
    p["n"] = np.where(p.vehicle_class == "CAR_JEEP", p.paid_count, p["count"])
    p["fee"] = p.amount / p.n.where(p.n > 0)
    p["usual_fee"] = p.groupby(["plaza_id", "vehicle_class"]).fee.transform(
        lambda f: f.shift(1).rolling(12, min_periods=3).median())
    tot = p.groupby(["plaza_id", "month"])["count"].sum()
    drop = (tot / tot.groupby(level=0).shift(1)).rename("vol_ratio")
    p["pass_share"] = p.ap_trips / p["count"].where(p["count"] > 0)

    s = s.merge(p[["plaza_id", "vehicle_class", "month", "usual_fee", "pass_share"]], how="left",
                on=["plaza_id", "vehicle_class", "month"]).merge(drop.reset_index(), on=["plaza_id", "month"], how="left")
    s["gap_rs"] = ((np.expm1(s.p50) - s.n).clip(lower=0) * s.usual_fee).where(s.z < Z, 0)
    s["pass_data"] = (s.vehicle_class == "CAR_JEEP") & (s.pass_share > 0.7)
    s.loc[s.pass_data, "gap_rs"] = 0

    r = s.groupby(["plaza_id", "month"]).agg(
        gap_cr=("gap_rs", lambda x: x.sum() / 1e7), z_min=("z", "min"), vol_ratio=("vol_ratio", "first"),
        pass_data=("pass_data", "any"),
        flagged=("z", lambda x: ",".join(s.loc[x.index][(x < Z) & ~s.loc[x.index, "pass_data"]].vehicle_class))).reset_index()
    r["label"] = np.select([r.vol_ratio < 0.2, r.flagged != ""], ["outage", "lead"], "normal")
    r.loc[r.label == "outage", "gap_cr"] = 0
    names = pd.read_parquet(P + "plazas_geo.parquet")[["plaza_id", "name", "piu", "project_type"]]
    r = r.merge(names, on="plaza_id")
    cluster = r[r.label == "lead"].groupby(["piu", "month"]).plaza_id.transform("count")
    r.loc[cluster[cluster >= 3].index, "label"] = "regional"
    r["rank"] = r[r.label == "lead"].groupby("month").gap_cr.rank(ascending=False, method="first")
    r.to_parquet(P + "ranked.parquet", index=False)

    print("labels per month (last 6):")
    print(r[r.month >= r.month.max() - pd.DateOffset(months=5)].pivot_table(
        index="month", columns="label", values="plaza_id", aggfunc="count").fillna(0).astype(int).to_string())
    for m in sorted(r.month.unique())[-2:]:
        w = r[(r.month == m)]
        print(f"\n{pd.Timestamp(m):%b %Y}: outages {sorted(w[w.label == 'outage'].name)}; "
              f"pass-file errors {sorted(w[w.pass_data].name)}; "
              f"regional {sorted(w[w.label == 'regional'].name)}")
        print(w[w.label == "lead"].sort_values("rank").head(10)[
            ["rank", "name", "piu", "gap_cr", "z_min", "flagged"]].round(2).to_string(index=False))

    # self-check against the cases found by hand
    lab = r.set_index(["name", "month"]).label
    assert lab[("Shahjahanpur Toll Plaza", pd.Timestamp("2026-08-01"))] == "outage"
    assert r[(r.name.str.startswith("Kaza")) & (r.month == "2026-08-01")].pass_data.iloc[0]


if __name__ == "__main__":
    main()
