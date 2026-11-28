"""In-memory view of the processed parquet files, plus the derived numbers the API serves.

Everything here is read-only and rebuilt at start-up from data/processed (produced by scripts/*.py).
Nothing is recomputed from the reported total being audited: "expected" always comes from the
forecaster (scores.parquet), which only saw earlier months and neighbouring plazas.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

Z = -3.0  # same threshold as scripts/rank.py
CLASSES = ["CAR_JEEP", "LCV", "BUS_TRUCK", "3_AXLE", "4_6_AXLE", "OSV"]
ROOT = Path(__file__).resolve().parents[2]
DATA = Path(os.environ.get("TOLLGUARD_DATA", ROOT / "data" / "processed"))

# Priority score: documented, configurable weights (synopsis 4.1, "audit-priority scoring").
WEIGHTS = {"exposure": 0.50, "strength": 0.25, "recurrence": 0.15, "evidence": 0.10}
COORD_TRUST = {"nhai": 1.0, "osm": 1.0, "village": 0.6, "piu": 0.3, "none": 0.0}


@dataclass
class Store:
    plazas: pd.DataFrame      # one row per plaza (plazas_geo)
    panel: pd.DataFrame       # plaza x month x class, with usual_fee
    ev: pd.DataFrame          # scores joined with panel: expected, band, gap_rs per class-month
    ranked: pd.DataFrame      # plaza x month, label + priority
    neighbours: pd.DataFrame
    rates: pd.DataFrame

    @property
    def months(self) -> list[pd.Timestamp]:
        return sorted(self.ranked.month.unique())


def _load(name: str) -> pd.DataFrame:
    return pd.read_parquet(DATA / f"{name}.parquet")


def build() -> Store:
    plazas = _load("plazas_geo")
    plazas["coord_quality"] = plazas.coord_quality.fillna("none")
    nb = _load("neighbours")
    plazas = plazas.merge(nb.groupby("plaza_id").size().rename("n_neighbours"), on="plaza_id", how="left")
    plazas["n_neighbours"] = plazas.n_neighbours.fillna(0).astype(int)

    # panel + usual fee (median fee per paid vehicle over the previous 12 months, as in rank.py)
    p = _load("panel").sort_values(["plaza_id", "vehicle_class", "month"]).reset_index(drop=True)
    p["n"] = np.where(p.vehicle_class == "CAR_JEEP", p.paid_count, p["count"])
    p["fee"] = p.amount / p.n.where(p.n > 0)
    p["usual_fee"] = p.groupby(["plaza_id", "vehicle_class"]).fee.transform(
        lambda f: f.shift(1).rolling(12, min_periods=3).median())
    p["pass_share"] = p.ap_trips / p["count"].where(p["count"] > 0)

    s = _load("scores")
    ev = s.merge(p[["plaza_id", "vehicle_class", "month", "amount", "usual_fee", "pass_share", "fee"]],
                 on=["plaza_id", "vehicle_class", "month"], how="left")
    ev["expected"] = np.expm1(ev.p50)
    ev["low"] = np.expm1(ev.p10)
    ev["high"] = np.expm1(ev.p90)
    ev["pass_data"] = (ev.vehicle_class == "CAR_JEEP") & (ev.pass_share > 0.7)
    ev["flag"] = (ev.z < Z) & ~ev.pass_data
    ev["gap_rs"] = ((ev.expected - ev.n).clip(lower=0) * ev.usual_fee).where(ev.flag, 0).fillna(0)

    r = _load("ranked")
    r = r.merge(plazas[["plaza_id", "ro", "coord_quality", "n_neighbours", "lat", "lon"]], on="plaza_id", how="left")
    r = r.sort_values(["plaza_id", "month"]).reset_index(drop=True)
    is_lead = r.label.isin(["lead", "regional"]).astype(int)
    r["recurrence"] = is_lead.groupby(r.plaza_id).transform(lambda x: x.shift(1).rolling(6, min_periods=1).sum()).fillna(0)
    r = _priority(r)
    return Store(plazas=plazas, panel=p, ev=ev, ranked=r, neighbours=nb, rates=_load("rates"))


def _priority(r: pd.DataFrame) -> pd.DataFrame:
    """0-100 audit priority for leads; parts kept as columns so the UI can show how it was built."""
    lead = r.label.isin(["lead", "regional"])
    # exposure: percentile of Rs gap among this month's leads (so one huge plaza can't flatten the rest)
    r["p_exposure"] = r[lead].groupby("month").gap_cr.rank(pct=True)
    # strength: z beyond -3, capped at -10
    r["p_strength"] = ((-r.z_min - 3) / 7).clip(0, 1)
    r["p_recurrence"] = (r.recurrence / 6).clip(0, 1)
    r["p_evidence"] = (r.coord_quality.map(COORD_TRUST).fillna(0) * 0.6 + (r.n_neighbours >= 3) * 0.4)
    score = sum(r[f"p_{k}"].fillna(0) * w for k, w in WEIGHTS.items()) * 100
    r["priority"] = score.where(lead)
    r.loc[r.label == "regional", "priority"] *= 0.6   # shared event likely: lower priority, still visible
    r["priority"] = r.priority.round(1)
    return r


_store: Store | None = None


def store() -> Store:
    global _store
    if _store is None:
        _store = build()
    return _store
