"""Do the confounder fixes actually remove false alarms? Compares naive vs fixed detectors.

1. Maha Kumbh (Feb 2025): own-history volume z-score vs share-of-PIU-group z-score.
2. Annual Pass (Aug 2025+): car fee/trip using raw count vs paid count (raw minus pass trips).
Usage: python -I scripts/check_confounders.py
"""
import numpy as np
import pandas as pd

Z = 3.0  # flag threshold, in robust z-score units


def rolling_z(s):
    """Robust z of each month vs the same series' previous 12 months (median/MAD)."""
    med = s.shift(1).rolling(12, min_periods=9).median()
    mad = (s.shift(1) - med).abs().rolling(12, min_periods=9).median()
    return (s - med) / (1.4826 * mad.replace(0, np.nan))


def main():
    panel = pd.read_parquet("data/processed/panel.parquet")
    plazas = pd.read_parquet("data/processed/plazas.parquet")[["plaza_id", "piu"]]
    tot = panel.groupby(["plaza_id", "month"], as_index=False)["count"].sum().merge(plazas, on="plaza_id")
    tot = tot.sort_values(["plaza_id", "month"])

    # naive: plaza vs its own history
    tot["z_naive"] = tot.groupby("plaza_id")["count"].transform(lambda s: rolling_z(np.log(s.clip(lower=1))))
    # fixed: plaza's share of its PIU group (shared regional shocks cancel)
    grp = tot.groupby(["piu", "month"])["count"].transform("sum")
    tot["share"] = tot["count"] / (grp - tot["count"]).replace(0, np.nan)
    tot["z_fixed"] = tot.groupby("plaza_id")["share"].transform(lambda s: rolling_z(np.log(s)))

    kumbh = tot[tot.piu.isin(["Prayagraj", "Mirzapur", "Varanasi"])]
    print("1. Maha Kumbh, Feb 2025, Prayagraj/Mirzapur/Varanasi PIUs")
    for col in ("z_naive", "z_fixed"):
        feb = kumbh[kumbh.month == "2025-02-01"]
        print(f"   {col}: {(feb[col].abs() > Z).sum()} of {feb[col].notna().sum()} plazas flagged")
    for col in ("z_naive", "z_fixed"):
        rate = (tot.loc[tot.month >= "2023-01-01", col].abs() > Z).mean()
        print(f"   national flag rate 2023+ {col}: {rate:.1%} of plaza-months")

    car = panel[panel.vehicle_class == "CAR_JEEP"].sort_values(["plaza_id", "month"]).copy()
    car["fee_raw"] = car.amount / car["count"].replace(0, np.nan)
    car["fee_paid"] = car.amount / car.paid_count.replace(0, np.nan)
    print("\n2. Annual Pass: plazas whose car fee/trip fell >10% vs 12 months earlier")
    for col in ("fee_raw", "fee_paid"):
        car["chg"] = car.groupby("plaza_id")[col].pct_change(12, fill_method=None)
        by_m = car[car.month >= "2025-09-01"].groupby("month").apply(
            lambda g: (g.chg < -0.10).sum() / g.chg.notna().sum(), include_groups=False)
        print(f"   {col}: mean {by_m.mean():.1%} of plazas/month flagged (Sep 2025 - Sep 2026)")
    pre = car[(car.month >= "2024-01-01") & (car.month < "2025-08-01")]
    print(f"   pre-pass baseline (Jan 2024 - Jul 2025): {(pre.chg < -0.10).sum() / pre.chg.notna().sum():.1%}")
    post = car[(car.month >= "2025-09-01") & car.chg.notna()]
    for imp, g in post.groupby("ap_imputed"):
        print(f"   ap_imputed={imp}: {(g.chg < -0.10).mean():.1%} flagged ({len(g)} plaza-months)")


if __name__ == "__main__":
    main()
