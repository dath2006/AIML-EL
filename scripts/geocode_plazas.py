"""Give every plaza coordinates, then a neighbour list.

Coordinates, best first:
  nhai    - NHAI RajMargyatra GPS, via the ForceGT/india-toll-plazas mirror (also gives official rates)
  osm     - an OpenStreetMap toll booth whose name matches the plaza, within 150 km of the plaza's PIU town
  village - plaza name geocoded (Nominatim) in a box around the PIU town
  piu     - PIU location; many plazas share it, so treat as approximate
PIU location = median of its NHAI-matched plazas when it has 2+, else Nominatim (which misplaces some,
e.g. "Dwarka" -> Gujarat, "Anantpur" -> ~1000 km off).
Usage: python -I scripts/geocode_plazas.py
Writes data/processed/plazas_geo.parquet, neighbours.parquet, rates.parquet
"""
import difflib
import json
import math
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

import pandas as pd

from build_panel import norm

CACHE = Path("data/raw/geocode_cache.json")
OSM = Path("data/raw/osm/toll_booths.json")
FGT = Path("data/raw/forcegt/latest.json")  # https://github.com/ForceGT/india-toll-plazas data/latest.json
UA = "TollGuard-AIML-college-project/0.1"
MAX_OSM_KM = 150      # OSM name match must be this close to the PIU town
NEIGHBOUR_KM = 120    # plazas within this radius are neighbours
MAX_NEIGHBOURS = 8


def km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def geocode(queries, near=None):
    """queries: list of strings. near: optional {query: (lat, lon)} to restrict search to a ~1 degree box."""
    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    for q in queries:
        if q in cache:
            continue
        params = {"q": q.split("|")[0], "countrycodes": "in", "format": "json", "limit": 1}
        if near and isinstance(near.get(q), list):
            la, lo = near[q]
            params.update(viewbox=f"{lo - 1},{la + 1},{lo + 1},{la - 1}", bounded=1)
        url = "https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(params)
        for attempt in range(4):  # Nominatim returns transient 503s under load
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=30) as r:
                    hit = json.load(r)
                break
            except (urllib.error.URLError, TimeoutError) as e:
                if getattr(e, "code", 503) != 503 or attempt == 3:
                    raise
                time.sleep(10 * (attempt + 1))
        cache[q] = [float(hit[0]["lat"]), float(hit[0]["lon"])] if hit else None
        CACHE.write_text(json.dumps(cache, indent=0))
        time.sleep(1.1)  # Nominatim policy: max 1 request/second
    return cache


# PIU names Nominatim can't resolve as written; RO in the suffix disambiguates the two Amravatis
PIU_FIX = {
    "Amravati - BZA": "Amaravati, Andhra Pradesh, India",
    "Amravati - NGP": "Amravati, Maharashtra, India",
    "Bongoigaon": "Bongaigaon, India",
    "EPE": "Ghaziabad, India",  # Eastern Peripheral Expressway PIU
    "Honanvar": "Honnavar, India",
    "Vasco Da Gam": "Vasco da Gama, India",
    "Vishakhapatnam": "Visakhapatnam, India",
}


def piu_query(piu):
    if not piu.strip(" -"):
        return None  # blank PIU: "India" alone would geocode to the country centroid
    if piu in PIU_FIX:
        return PIU_FIX[piu]
    s = re.sub(r"\(.*?\)|PIU[- ]*|\bMoRTH\b|-?\s*\d+$", " ", piu, flags=re.I)
    return re.sub(r"\s+", " ", s).strip(" -") + ", India"


def osm_points():
    pts = []
    for e in json.loads(OSM.read_text(encoding="utf-8"))["elements"]:
        t = e.get("tags", {})
        lat, lon = e.get("lat", e.get("center", {}).get("lat")), e.get("lon", e.get("center", {}).get("lon"))
        for key in ("name", "name:en", "alt_name", "official_name"):
            if t.get(key) and norm(t[key]):
                pts.append((norm(t[key]), (lat, lon)))
    return pts


# FGT names carry suffixes ("close loop", "entry exit", "KM 24", "(Ch. 27+335)"); strip both sides alike
SUFFIX = r"\b(close|closed|loop|entry|exit|user|virtual|dme|km|ch|at)\b"


def key(s):
    s = norm(re.sub(r"\(.*?\)", " ", s))
    return re.sub(r"\s+", " ", re.sub(SUFFIX + r"|\d+", " ", s)).strip()


def match_fgt(p, fgt):
    """Our plaza -> FGT row index. Exact key first; fuzzy/word-subset only if very close or near the PIU."""
    idx = {}
    for i, x in enumerate(fgt):
        idx.setdefault(key(x["tollplaza_name"]), []).append(i)
    ll = lambda i: (float(fgt[i]["latitude"]), float(fgt[i]["longitude"]))
    nearest = lambda cands, piu: min(cands, key=lambda i: km(ll(i), piu)) if isinstance(piu, list) else cands[0]
    hit = {}
    for r in p.itertuples():  # pass 1: exact key (trusted even if far: PIU geocodes can be wrong)
        if key(r.name) in idx:
            hit[r.plaza_id] = nearest(idx[key(r.name)], r.piu_ll)
    piu_fix = {}  # PIU location from its matched plazas
    for piu, g in p[p.plaza_id.isin(hit)].groupby("piu"):
        if len(g) >= 2:
            pts = [ll(hit[i]) for i in g.plaza_id]
            piu_fix[piu] = [sorted(a)[len(a) // 2] for a in zip(*pts)]
    p["piu_ll"] = [piu_fix.get(r.piu, r.piu_ll) for r in p.itertuples()]
    taken, keys = set(hit.values()), list(idx)
    for r in p[~p.plaza_id.isin(hit)].itertuples():  # pass 2/3: fuzzy, then whole-word subset
        k = key(r.name)
        if len(k) < 4:
            continue
        fz = difflib.get_close_matches(k, keys, 1, 0.85)
        sub = [c for c in keys if len(k) >= 5 and (set(k.split()) <= set(c.split()) or set(c.split()) <= set(k.split()))
               and len(c) >= 5]
        for c in fz + sub:
            free = [j for j in idx[c] if j not in taken]
            if not free:
                continue
            i = nearest(free, r.piu_ll)
            close = difflib.SequenceMatcher(None, k, c).ratio() >= 0.9
            near = isinstance(r.piu_ll, list) and km(ll(i), r.piu_ll) <= MAX_OSM_KM
            if near or (close and c in fz):
                hit[r.plaza_id] = i
                taken.add(i)
                break
    # drop impossible points: outside India, or >300 km from the median of the PIU's other matches
    # (catches broken GPS like Ramagopalapuram and wrong same-name hits; "Morth XX" PIUs span a whole state)
    pts = p.assign(ll=p.plaza_id.map(lambda i: ll(hit[i]) if i in hit else None)).dropna(subset=["ll"])
    med = {piu: [sorted(a)[len(a) // 2] for a in zip(*g.ll)] for piu, g in pts.groupby("piu") if len(g) >= 3}
    bad = [r.plaza_id for r in pts.itertuples()
           if not (6 < r.ll[0] < 37 and 68 < r.ll[1] < 98)
           or (r.piu in med and not r.piu.lower().startswith("morth") and km(r.ll, med[r.piu]) > 300)]
    print(f"dropped {len(bad)} implausible NHAI matches:", sorted(p.set_index("plaza_id").loc[bad, "name"]))
    return {k: v for k, v in hit.items() if k not in bad}


RATE_COLS = {"CAR_JEEP": "car_single", "LCV": "lcv_single", "BUS_TRUCK": "bus_single",
             "3_AXLE": "multiaxle_single", "4_6_AXLE": "axle_4_6_single", "OSV": "axle_7_plus_single"}


def main():
    p = pd.read_parquet("data/processed/plazas.parquet")
    p["piu_q"] = p.piu.map(piu_query)
    cache = geocode(sorted(p.piu_q.dropna().unique()))
    p["piu_ll"] = p.piu_q.map(lambda q: cache.get(q) if isinstance(q, str) else None)
    fgt = [x for x in json.loads(FGT.read_text(encoding="utf-8")) if x.get("latitude") and x.get("longitude")]
    hit = match_fgt(p, fgt)
    print(f"matched to NHAI/FGT: {len(hit)} of {len(p)}")

    # plaza names are mostly villages: search for the name inside a box around the PIU town.
    # "|piu" suffix keeps cache keys unique when two PIUs have a same-named village
    p["village_q"] = p.name.map(lambda s: norm(s).title()) + "|" + p.piu
    near = dict(zip(p.village_q, p.piu_ll))
    cache = geocode([q for q in p.village_q if isinstance(near[q], list) and q.split("|")[0]], near)

    pts = osm_points()
    names = sorted({n for n, _ in pts})
    lat, lon, quality = [], [], []
    for r in p.itertuples():
        k, best = norm(r.name), None
        cands = [k] if k in names else difflib.get_close_matches(k, names, n=3, cutoff=0.88)
        for c in cands:
            for n, ll in pts:
                if n == c and (r.piu_ll is None or km(ll, r.piu_ll) <= MAX_OSM_KM):
                    best = ll
                    break
            if best:
                break
        village = cache.get(r.village_q)
        if r.plaza_id in hit:
            x = fgt[hit[r.plaza_id]]
            ll, q = (float(x["latitude"]), float(x["longitude"])), "nhai"
        elif best:
            ll, q = best, "osm"
        elif village and r.piu_ll and km(village, r.piu_ll) <= MAX_OSM_KM:
            ll, q = village, "village"
        else:
            ll, q = r.piu_ll, "piu" if r.piu_ll else "none"
        lat.append(ll[0] if ll else None)
        lon.append(ll[1] if ll else None)
        quality.append(q)
    p["lat"], p["lon"], p["coord_quality"] = lat, lon, quality
    f = lambda col: [fgt[hit[i]].get(col) if i in hit else None for i in p.plaza_id]
    p["fgt_name"], p["nh_no"], p["project_type"] = f("tollplaza_name"), f("nh_no"), f("project_type")
    p["fgt_source"] = f("data_source")

    # official single-journey rates (current snapshot only; fees revise every April). Contact fields not kept.
    rates = pd.DataFrame([{"plaza_id": i, "vehicle_class": vc, "rate_single": pd.to_numeric(fgt[j].get(col), errors="coerce"),
                           "rate_effective": fgt[j].get("rate_effective_date")}
                          for i, j in hit.items() for vc, col in RATE_COLS.items()]).dropna(subset=["rate_single"])
    rates = rates[rates.rate_single > 0]
    print(f"rates: {rates.plaza_id.nunique()} plazas, {len(rates)} plaza-class rows")
    rates.to_parquet("data/processed/rates.parquet", index=False)
    print(p.coord_quality.value_counts().to_string())
    print("PIUs not geocoded:", sorted(p.loc[p.piu_ll.isna(), "piu"].unique()))
    p.drop(columns=["piu_ll"]).to_parquet("data/processed/plazas_geo.parquet", index=False)

    # neighbours: nearest plazas within NEIGHBOUR_KM (PIU-level points tie at distance 0)
    g = p.dropna(subset=["lat"]).reset_index(drop=True)
    rows = []
    for a in g.itertuples():
        d = sorted((km((a.lat, a.lon), (b.lat, b.lon)), b.plaza_id) for b in g.itertuples() if b.plaza_id != a.plaza_id)
        rows += [{"plaza_id": a.plaza_id, "neighbour_id": nid, "km": round(dist, 1)}
                 for dist, nid in d[:MAX_NEIGHBOURS] if dist <= NEIGHBOUR_KM]
    nb = pd.DataFrame(rows)
    print(f"neighbour edges={len(nb)}; plazas with >=3 neighbours: "
          f"{(nb.groupby('plaza_id').size() >= 3).sum()} of {len(p)}")
    nb.to_parquet("data/processed/neighbours.parquet", index=False)


if __name__ == "__main__":
    main()
