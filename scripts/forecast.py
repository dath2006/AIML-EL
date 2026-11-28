"""Baseline "expected traffic" model: global LightGBM quantile forecaster with neighbour features.

Unit: plaza x vehicle class x month. Target y = log1p(paid vehicles) (cars: Annual Pass trips removed).
The model predicts y - base, base = lag1 + stable neighbours' same-month change.
Score z = (y - p50) / ((p90 - p10) / 2.563): negative = fewer vehicles than expected.
Walk-forward: each test window is predicted by models trained only on earlier months.

Usage: python -I scripts/forecast.py
Writes data/processed/scores.parquet (out-of-fold p10/p50/p90 + z for every test plaza-class-month)
"""
import lightgbm as lgb
import numpy as np
import pandas as pd

P = "data/processed/"
FOLDS = ["2024-07-01", "2025-01-01", "2025-07-01", "2026-01-01", "2026-10-01"]  # test window edges
QUANTILES = (0.1, 0.5, 0.9)
Z = 3.0
FEATURES = ["lag1", "lag2", "lag3", "lag12", "roll3", "yoy_prev", "nb_yoy", "nb_mom", "nb_n",
            "moy", "vclass", "months_since_pass", "zero_cash", "is_mlff", "age", "project", "ap_imputed"]
CATS = ["vclass", "project"]


def load():
    p = pd.read_parquet(P + "panel.parquet")
    g = pd.read_parquet(P + "plazas_geo.parquet")[["plaza_id", "first_month", "project_type"]]
    p["n"] = np.where(p.vehicle_class == "CAR_JEEP", p.paid_count, p["count"])
    return p.merge(g, on="plaza_id")


def features(p):
    p = p.sort_values(["plaza_id", "vehicle_class", "month"]).copy()
    p["y"] = np.log1p(p.n)
    # lags by calendar month, not row position (a plaza can skip months)
    p["t"] = (p.month.dt.year - 2022) * 12 + p.month.dt.month - 1
    key = ["plaza_id", "vehicle_class", "t"]
    base = p[key + ["y"]]
    for k in (1, 2, 3, 12, 13):
        p = p.merge(base.assign(t=base.t + k).rename(columns={"y": f"lag{k}"}), on=key, how="left")
    p["roll3"] = p[["lag1", "lag2", "lag3"]].mean(axis=1)
    p["yoy_prev"] = p.lag1 - p.lag13

    # neighbours, same class, SAME month: shared regional shocks (festivals, floods, policy) show up here.
    # Fixed neighbour list from neighbours.parquet, so group composition doesn't drift.
    nb = pd.read_parquet(P + "neighbours.parquet")[["plaza_id", "neighbour_id"]]
    d = p[["plaza_id", "vehicle_class", "t", "y", "lag1", "lag12"]].assign(
        yoy=lambda x: x.y - x.lag12, mom=lambda x: x.y - x.lag1)
    # only established neighbours (traded a year ago): a new plaza's ramp-up is not a regional shock.
    # No cap on the size of the change: Kumbh-month neighbours rose x2.2 (median) and must count.
    d = d[(d.lag12 > 3.9) & (d.lag1 > 3.9)]
    m = nb.merge(d.rename(columns={"plaza_id": "neighbour_id"}), on="neighbour_id")
    agg = m.groupby(["plaza_id", "vehicle_class", "t"]).agg(
        nb_yoy=("yoy", "median"), nb_mom=("mom", "median"), nb_n=("yoy", "count")).reset_index()
    p = p.merge(agg, on=key, how="left")

    p["moy"] = p.month.dt.month
    p["months_since_pass"] = ((p.t - 43).clip(lower=-1)).where(p.vehicle_class == "CAR_JEEP", -1)  # Aug 2025 = 43
    p["zero_cash"] = (p.month >= "2026-04-01").astype(int)  # MoRTH: no cash at NH plazas from 10 Apr 2026
    p["age"] = (p.month - p.first_month).dt.days // 30
    p["is_mlff"] = p.is_mlff.astype(int)
    p["ap_imputed"] = p.ap_imputed.astype(int)
    p["project"] = p.project_type.fillna("unknown").str.strip().str.lower().replace(
        {"pf": "public funded", "bot(toll)": "bot (toll)", "bot": "bot (toll)"})
    for c in CATS:
        p[c] = (p.vehicle_class if c == "vclass" else p[c]).astype("category")
    # base = last month x neighbours' change this month. The model learns the deviation from it, because trees
    # can't extrapolate: a Kumbh-sized surge never seen in training must still pass straight through.
    # Anchored on last month (not last year) so a plaza's own permanent level shift (new bypass) isn't a flag.
    p["base"] = p.lag1 + p.nb_mom.fillna(0)
    # need history: lag12 present and series not tiny (log1p(50) ~ 3.9)
    return p[p.lag12.notna() & p.lag1.notna() & (p.lag12 > 3.9)].reset_index(drop=True)


def fit_predict(train, test):
    out = {}
    for q in QUANTILES:
        m = lgb.LGBMRegressor(objective="quantile", alpha=q, n_estimators=600, learning_rate=0.05,
                              num_leaves=63, min_child_samples=50, subsample=0.8, subsample_freq=1,
                              colsample_bytree=0.8, verbose=-1)
        m.fit(train[FEATURES], train.y - train.base, categorical_feature=CATS)
        out[q] = test.base.values + m.predict(test[FEATURES])
    lo, mid, hi = np.sort(np.vstack([out[q] for q in QUANTILES]), axis=0)  # no quantile crossing
    return lo, mid, hi, m


def walk_forward(f):
    parts = []
    for a, b in zip(FOLDS, FOLDS[1:]):
        tr, te = f[f.month < a], f[(f.month >= a) & (f.month < b)].copy()
        te["p10"], te["p50"], te["p90"], _ = fit_predict(tr, te)
        parts.append(te)
    s = pd.concat(parts)
    s["z"] = (s.y - s.p50) / ((s.p90 - s.p10) / 2.563).clip(lower=0.01)
    return s


def naive_z(s):
    """Baseline detector: seasonal naive forecast, residual scaled by the series' own robust spread."""
    pred = s.lag12 + s.yoy_prev
    r = s.y - pred
    mad = r.abs().groupby([s.plaza_id, s.vehicle_class]).transform("median") * 1.4826
    return pred, r / mad.clip(lower=0.01)


def report(s):
    print("\n== Accuracy (out-of-fold, all test months) ==")
    ape = lambda pred: (np.expm1(pred) / np.expm1(s.y) - 1).abs().median()
    pred_naive, s["z_naive"] = naive_z(s)
    print(f"median abs % error  last month: {ape(s.lag1):.1%}   seasonal naive: {ape(pred_naive):.1%}"
          f"   LightGBM p50: {ape(s.p50):.1%}")
    print(f"p10-p90 coverage (target 80%): {((s.y >= s.p10) & (s.y <= s.p90)).mean():.1%}")
    for a, b in zip(FOLDS, FOLDS[1:]):
        w = s[(s.month >= a) & (s.month < b)]
        print(f"  fold {a[:7]}..{b[:7]}  rows={len(w):6d}  MAPE={(np.expm1(w.p50) / np.expm1(w.y) - 1).abs().median():.1%}"
              f"  cover={((w.y >= w.p10) & (w.y <= w.p90)).mean():.1%}")

    print(f"\n== False alarms: share of plaza-class-months with |z| > {Z} ==")
    for name, w in [("all test months", s),
                    ("Maha Kumbh Feb 2025, Prayagraj/Mirzapur/Varanasi PIUs",
                     s[(s.month == "2025-02-01") & s.plaza_id.isin(KUMBH)]),
                    ("cars after Annual Pass (Sep 2025+)", s[(s.vclass == "CAR_JEEP") & (s.month >= "2025-09-01")]),
                    ("after zero-cash (Apr 2026+)", s[s.month >= "2026-04-01"])]:
        print(f"  {name:55s} model {(w.z.abs() > Z).mean():5.1%}   naive {(w.z_naive.abs() > Z).mean():5.1%}")


def inject_test(s):
    """Remove d% of vehicles from random plaza-class-months in the test windows, re-score, measure recall.
    Models are refit per fold on clean history, as in production (frauds are unseen)."""
    print("\n== Synthetic leakage: one month of a plaza-class loses d% of vehicles ==")
    raw = load()
    cand = s[(s.n > 2000)][["plaza_id", "vehicle_class", "month"]]
    pick = cand.sample(frac=0.01, random_state=1)
    for d in (0.10, 0.20, 0.30):
        r = raw.merge(pick.assign(hit=True), on=["plaza_id", "vehicle_class", "month"], how="left")
        r["hit"] = r.hit.fillna(False).astype(bool)
        r.loc[r.hit, "n"] = (r.loc[r.hit, "n"] * (1 - d)).round()
        g = walk_forward(features(r))  # "hit" column rides through features()
        _, g["z_naive"] = naive_z(g)
        line = f"  d={d:.0%}  injected={g.hit.sum()}"
        for col in ("z", "z_naive"):
            # rank most-negative first within each month; auditors see the top 50 series per month
            rank = g.groupby("month")[col].rank(method="first")
            line += f" | {'model' if col == 'z' else 'naive'}: z<-{Z:.0f} recall {(g[g.hit][col] < -Z).mean():.0%}," \
                    f" top-50/month recall {(rank[g.hit] <= 50).mean():.0%}"
        print(line)


def atraila(s):
    a = s[s.plaza_id == ATRAILA].groupby("month").apply(
        lambda w: pd.Series({"z_min": w.z.min(), "cls": w.loc[w.z.idxmin(), "vehicle_class"],
                             "z_car": w.loc[w.vehicle_class == "CAR_JEEP", "z"].sum()}), include_groups=False)
    print("\n== Atraila Shiv Gulam: monthly z (raid late Jan 2025) ==")
    print(a.round(2).to_string())


def main():
    global KUMBH, ATRAILA
    g = pd.read_parquet(P + "plazas.parquet")
    KUMBH = set(g[g.piu.isin(["Prayagraj", "Mirzapur", "Varanasi"])].plaza_id)
    ATRAILA = g[g.name.str.contains("ATRAILA", case=False)].plaza_id.iloc[0]
    f = features(load())
    print(f"rows={len(f)} series={f.groupby(['plaza_id', 'vehicle_class']).ngroups} "
          f"months={f.month.min():%Y-%m}..{f.month.max():%Y-%m}")
    s = walk_forward(f)
    report(s)
    atraila(s)
    s[["plaza_id", "vehicle_class", "month", "n", "y", "p10", "p50", "p90", "z"]].to_parquet(P + "scores.parquet", index=False)
    inject_test(s)

    # feature importance from a model on all data (for the slide, not for scoring)
    _, _, _, m = fit_predict(f, f.head(1))
    imp = pd.Series(m.booster_.feature_importance("gain"), FEATURES).sort_values(ascending=False)
    print("\n== Feature importance (gain share, p90 model on all data) ==")
    print((imp / imp.sum()).round(3).head(10).to_string())


if __name__ == "__main__":
    main()
