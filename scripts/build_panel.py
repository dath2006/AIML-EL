"""Build the modelling panel: stable plaza IDs + Annual-Pass-adjusted car counts.

Usage: python -I scripts/build_panel.py
Reads  data/processed/fastag_vc_monthly.parquet, data/processed/annual_pass_monthly.parquet
Writes data/processed/plazas.parquet  (one row per plaza_id)
       data/processed/panel.parquet   (plaza_id x month x vehicle_class)
"""
import re
import unicodedata

import pandas as pd

P = "data/processed/"
GENERIC = r"\b(toll|plaza|fee|tollplaza|tp|fp|nh|mlff)\b"

# Spelling changes found by fuzzy matching names whose months don't overlap; each pair was checked by hand.
# Rejected: Arathala/Rathara (2-year gap), Ghagga/Ghagghar (both active in 2026, likely different plazas).
ALIASES = {
    "Sarai Sundarpur Fee Plaza": "Sarai Sunderpur",
    "Ghagghar Toll Plaza": "Ghaggar Toll Plaza",
    "Khalilpur NH fee plaza": "Khalilpur Fee Plaza",
    "Chhajarsi Toll Plaza": "Chajjarasi",
}


def clean(s):
    # Some names are UTF-8 mis-decoded as cp1252 upstream ("â€‹" = zero-width space, "Â " = nbsp)
    try:
        s = s.encode("cp1252").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        pass
    # then drop zero-width chars (category Cf); U+FFFD/nbsp/stray "Â" become spaces
    s = "".join(" " if c in "�\xa0\xc2" else c for c in s if unicodedata.category(c) != "Cf")
    return re.sub(r"\s+", " ", s).strip()


def norm(s):
    s = re.sub(r"[^a-z0-9 ]", " ", clean(s).lower())
    return re.sub(r"\s+", " ", re.sub(GENERIC, " ", s)).strip()


def assign_ids(v):
    """Same normalised name -> same plaza, unless both names are active for >1 month at once."""
    v["raw_name"] = v.plaza_name
    v["plaza_name"] = v.plaza_name.map(clean).replace(ALIASES)
    span = v.groupby("plaza_name").month.agg(["min", "max", "nunique"]).reset_index()
    span["k"] = span.plaza_name.map(norm)
    ids = {}
    for k, g in span.sort_values("min").groupby("k"):
        groups = []  # list of (canonical_name, set_of_months)
        for name in g.plaza_name:
            months = set(v.loc[v.plaza_name == name, "month"])
            for grp in groups:
                if len(grp[1] & months) <= 1:  # one month of overlap allowed at a rename
                    grp[1].update(months)
                    ids[name] = grp[0]
                    break
            else:
                groups.append((name, months))
                ids[name] = name
    v["canonical"] = v.plaza_name.map(ids)
    canon = sorted(v.canonical.unique())
    v["plaza_id"] = v.canonical.map({c: f"P{i:04d}" for i, c in enumerate(canon)})
    return v


def main():
    v = pd.read_parquet(P + "fastag_vc_monthly.parquet")
    ap = pd.read_parquet(P + "annual_pass_monthly.parquet")
    v["month"] = pd.to_datetime(v.month)
    ap["month"] = pd.to_datetime(ap.month)
    v["is_mlff"] = v.plaza_name.str.contains("mlff", case=False)
    v = assign_ids(v)

    # a rename month can list the plaza twice; sum them
    panel = (v.groupby(["plaza_id", "month", "vehicle_class"], as_index=False)
             .agg(count=("count", "sum"), amount=("amount", "sum"), is_mlff=("is_mlff", "max")))

    # Annual Pass trips are inside CAR_JEEP counts at Rs 0 (verified: subtracting them restores
    # national car fee/trip to its pre-pass ~Rs75). Keep raw count, add paid count.
    ap["plaza_name"] = ap.plaza_name.map(clean).replace(ALIASES)
    name_to_id = v.drop_duplicates("plaza_name").set_index("plaza_name").plaza_id
    ap["plaza_id"] = ap.plaza_name.map(name_to_id)
    print(f"annual pass rows without a plaza match: {ap.plaza_id.isna().sum()} of {len(ap)}")
    ap = ap.dropna(subset=["plaza_id"]).groupby(["plaza_id", "month"], as_index=False).ap_trips.sum()
    ap["vehicle_class"] = "CAR_JEEP"
    panel = panel.merge(ap, on=["plaza_id", "month", "vehicle_class"], how="left")
    # IHMCL's pass files skip some plazas in some months (719-1113 listed per month); a missing row
    # is not zero trips (81% of those plaza-months showed a false >10% car-fee drop). Impute from the
    # plaza's own pass share in other months, else the PIU's median share that month.
    car = panel.vehicle_class == "CAR_JEEP"
    post = car & (panel.month >= "2025-09-01")  # Aug 2025 file covers 15-31 Aug only; leave as is
    panel["ap_imputed"] = post & panel.ap_trips.isna()
    share = panel.ap_trips / panel["count"].where(panel["count"] > 0)
    panel["piu"] = panel.plaza_id.map(v.drop_duplicates("plaza_id").set_index("plaza_id").piu)
    own = share.where(post).groupby(panel.plaza_id).transform("median")
    piu_m = share.where(post).groupby([panel.piu, panel.month]).transform("median")
    est = (own.fillna(piu_m) * panel["count"]).round()
    panel["ap_trips"] = panel.ap_trips.fillna(est.where(panel.ap_imputed)).fillna(0).astype(int)
    panel = panel.drop(columns="piu")
    print(f"car plaza-months with imputed pass trips: {panel.ap_imputed.sum()} of {post.sum()}")
    panel["paid_count"] = (panel["count"] - panel.ap_trips).clip(lower=0)

    last = v.sort_values("month").groupby("plaza_id").last()
    plazas = pd.DataFrame({
        "plaza_id": last.index, "name": last.canonical.values,
        "piu": last.piu.values, "ro": last.ro.values,
        "first_month": v.groupby("plaza_id").month.min().values,
        "last_month": v.groupby("plaza_id").month.max().values,
        "n_months": v.groupby("plaza_id").month.nunique().values,
        "aliases": v.groupby("plaza_id").raw_name.unique().map(lambda a: "; ".join(sorted(a))).values,
        "mlff_from": v[v.is_mlff].groupby("plaza_id").month.min().reindex(last.index).values,
    })
    print(f"names={v.plaza_name.nunique()} -> plazas={len(plazas)}; panel rows={len(panel)}")
    plazas.to_parquet(P + "plazas.parquet", index=False)
    panel.to_parquet(P + "panel.parquet", index=False)

    # self-checks
    assert not panel.duplicated(["plaza_id", "month", "vehicle_class"]).any()
    assert plazas.loc[plazas.name.str.startswith("Daulatpura")].shape[0] >= 2, "Daulatpura must stay split"
    galia = plazas[plazas.aliases.str.contains("Galia")]
    assert len(galia) == 1 and galia.n_months.iloc[0] == 57, "Galia rename must join into one series"


if __name__ == "__main__":
    main()
