# Data findings

Updated 2026-11-06. Run the scripts in this order (from the project root, using `.venv`):

| Step | Script | Output |
|---|---|---|
| 1 | `scripts/parse_ihmcl.py data/raw/ihmcl data/processed/fastag_vc_monthly.parquet` | raw FASTag table |
| 2 | `scripts/parse_annual_pass.py data/raw/ihmcl/annual_pass data/processed/annual_pass_monthly.parquet` | Annual Pass trips |
| 3 | `scripts/build_panel.py` | `plazas.parquet`, `panel.parquet` |
| 4 | `scripts/geocode_plazas.py` | `plazas_geo.parquet`, `neighbours.parquet`, `rates.parquet` |
| 5 | `scripts/check_confounders.py` | false-alarm check (prints only) |
| 6 | `scripts/forecast.py` | `scores.parquet` (walk-forward p10/p50/p90 + z); prints validation |
| 7 | `scripts/rank.py` | `ranked.parquet` (monthly labelled, ranked plaza list) |

Setup: `uv pip install --python .venv/Scripts/python.exe -r requirements.txt` (the venv has no pip).

## Sources (all public, no login)
- **FASTag by plaza x month x vehicle class:** IHMCL "VC Wise Monthly ETC FASTag Data", https://ihmcl.co.in/etc-transaction-reports/
- **Annual Pass trips by plaza x month:** same IHMCL page, Aug 2025 to Sep 2026
- **Coordinates + official rates + project type:** NHAI RajMargyatra, via the community mirror
  https://github.com/ForceGT/india-toll-plazas (`data/latest.json`, snapshot 2026-07-07; 1,209 NH + 465 state plazas).
  Not an official NHAI product. Personal contact fields in it are not kept.
- **Fallback coordinates:** OpenStreetMap toll booths (Overpass API, ODbL) + Nominatim geocoding of village and PIU names
- Not available: Dataful plaza master (paid), NHAI TIS (unreachable from here), NPCI plaza master (PDFs removed)

## The panel
- 57 consecutive months, Jan 2022 to Sep 2026, no gaps
- 1,346 raw name spellings -> **1,325 plazas** with stable IDs (`P0000`...)
  - same name after normalising -> same plaza, unless both names are active for more than one month
    (keeps Daulatpura "Fee Plaza" and "Toll Plaza" apart: two real plazas)
  - 4 spelling changes merged by hand (e.g. Ghaggar/Ghagghar); 2 rejected
  - fixed mojibake and zero-width characters in names from the PDFs
- 6 vehicle classes, count + amount (INR); car rows also carry `ap_trips`, `paid_count`, `ap_imputed`
- 7 plazas convert to MLFF (barrier-less tolling) in Sep 2026: a structural break, kept as `mlff_from`
- Class columns vs the PDF's own TOTAL: **all match** except 8 plaza-months off by Rs 2 (NH48 Mumbai-Pune; IHMCL rounding).
  The earlier 1,265 mismatches (2.3%) were a parser bug: the Sep 2026 PDF names the column `4-6_AXLE_CNT` (hyphen),
  so every plaza's 4-6 axle trucks read as 0 for that month (53.2M trips, ~Rs 2,600 cr). Fixed by normalising
  header names; the parser now fails loudly if a class column is missing.
- FASTag only: cash and exempt traffic are not in this data

## Coordinates
| Quality | Plazas (before mirror) | Plazas now | Meaning |
|---|---|---|---|
| nhai | - | **1,114** | NHAI GPS from the mirror, matched by name |
| osm | 116 | 1 | OSM toll booth with matching name, within 150 km of the PIU town |
| village | 518 | 56 | Plaza name geocoded inside a box around the PIU town |
| piu | 688 | 152 | PIU location; many plazas share one point |
| none | 3 | 2 | blank PIU |

Name matching (both sides normalised; suffixes like "close loop", "TP 12", "(Ch. 27+335)" stripped):
1. exact name: trusted, nearest to the PIU if several share it
2. fuzzy (>=0.85) or whole-word subset: kept only if similarity >=0.9 or within 150 km of the PIU
3. dropped if outside India or >300 km from the median of the PIU's other matches (7 dropped, e.g.
   Ramagopalapuram has broken GPS in the mirror)

Checks:
- 109 of 115 plazas that had an independent OSM point agree with NHAI within 1 km (median 0 km); 6 differ by 24-270 km
- 191 non-exact matches reviewed by eye: spelling variants (Attibelle/Attibele, Chowlagere/Chowlaggere)
- PIU location is now the median of its NHAI-matched plazas; Nominatim had misplaced some PIU towns
  ("Dwarka" -> Gujarat instead of Delhi, "Anantpur" ~1,000 km off)
- Atraila's neighbours are now real plazas 29-67 km away (Gopalpur, Masuriha, Lalanagar, Handiya...)
- 211 plazas unmatched: mostly state toll roads (Haryana/Rajasthan), expressway ramp plazas (DME, KMP "klepkm..")
Neighbours: up to 8 plazas within 120 km; 1,320 of 1,325 plazas have at least 3.

## Official rates (fee check, P5)
`rates.parquet`: single-journey rate per plaza x class for 983 plazas (FY 2026-27 snapshot; rates revise each April,
so compare only against Apr 2026+ data). Class map: CAR_JEEP=car, LCV=lcv, BUS_TRUCK=bus, 3_AXLE=multiaxle,
4_6_AXLE=axle_4_6, OSV=axle_7_plus.

FASTag fee per paid vehicle (Apr-Sep 2026) / official single rate, 970 plazas with >1,000 vehicles:

| Class | p5 | median | p95 |
|---|---|---|---|
| CAR_JEEP | 0.71 | 0.88 | 1.05 |
| LCV | 0.73 | 0.87 | 0.97 |
| BUS_TRUCK | 0.68 | 0.86 | 0.98 |
| 3_AXLE | 0.74 | 0.92 | 1.00 |
| 4_6_AXLE | 0.79 | 0.94 | 1.00 |

- Below 1 as expected: return-journey, monthly and local passes are discounted.
- 37 plazas fall outside 0.5-1.2x in some class. Leads, not findings: when every class is off by the same factor
  (Abul Khurana, Bagaliya, Jassi Baghwali ~2x) the likely cause is a stale rate or wrong match in the mirror.
- `project_type` (Public Funded 860, BOT 190, HAM 21...) is now a plaza feature: operator incentives differ by contract type.

## Confounders and whether the fixes work
Measured with `check_confounders.py` (robust z-score > 3 = flag).

| Confounder | Naive detector | With fix | Verdict |
|---|---|---|---|
| Maha Kumbh, Feb 2025 (15 plazas in Prayagraj/Mirzapur/Varanasi PIUs) | 15 of 15 flagged | 7 of 15 (share of PIU group) | Halved. Plazas nearest Prayagraj surged more than their group, so an event calendar is still needed |
| FASTag Annual Pass, car fee/trip drop >10% YoY | 80.8% of plazas/month | 12.9% (paid trips only) | Big improvement, still far above the 1.7% pre-pass baseline |
| PIU renamed (Mirzapur -> Varanasi) | series breaks | stable plaza ID | Fixed |

Annual Pass detail:
- Pass trips are inside the car counts at Rs 0. Removing them brings national car fee/paid trip back to Rs 74-81 (pre-pass ~Rs 75).
- IHMCL's pass files skip plazas in some months (719-1,113 listed). Plazas missing from a month's file were
  81% falsely flagged. Imputing their pass trips cuts that to 36%. Listed plazas: 8.3%.
- What remains goes to the model: compare car-fee drift with neighbours, plus a "months since pass launch" feature.

Neighbour-share detector caveat: its national flag rate (6.2%) is *higher* than naive (4.2%), because group
totals jump when a plaza opens or closes in the PIU. The trained model must use a stable neighbour set.

## Atraila Shiv Gulam (Mirzapur) back-test
UP STF raid: late January 2025 (parallel software, cash vehicles marked exempt).

Atraila FASTag volume as a share of 3 same-area plazas (Gopalpur, Hauj, Pratappur), quarterly:

| Period | Share |
|---|---|
| 2023 Q2 - 2024 Q4 (pre-raid) | 0.201 - 0.220 (stable) |
| 2025 Q1 (raid + Kumbh) | 0.222 |
| 2025 Q2 - 2026 Q2 (post-raid) | 0.236 - 0.255 |
| 2026 Q3 | 0.203 |

- After the raid, Atraila's recorded volume rose about 15-20% relative to its neighbours and stayed up.
  This fits the scam: vehicles pushed to the parallel cash system now pay through FASTag.
- Honest limit: before the raid the share was flat, so FASTag data alone would not have flagged Atraila in advance.
  What the data gives is an estimate of how much traffic went missing (the post-raid step).
- Open anomaly: Atraila volume drops 162k (Jul 2026) -> 95k (Aug) -> 142k (Sep), while neighbours fall far less in Aug.
  (The Sep figure was understated by the parser bug above; the Aug dip is real.)

## Baseline forecaster (`forecast.py`)
Global LightGBM, one model per quantile (p10/p50/p90), over all plaza x vehicle-class series.
- Target: log(paid vehicles). The model predicts the deviation from a base = last month x the median same-month change
  at the plaza's established neighbours (fixed list, must have traded a year ago).
  Why a base: trees can't extrapolate, so a Kumbh-sized surge never seen in training has to pass through the base.
  Why last month (not last year): a plaza's own permanent shift (new bypass) shouldn't flag forever.
- Features: own lags 1/2/3/12, recent YoY, neighbours' same-month MoM/YoY change and count, month of year, class,
  months since Annual Pass, zero-cash flag (Apr 2026+), MLFF, plaza age, contract type, imputed-pass flag.
- Score z = (actual - p50) / ((p90 - p10) / 2.563); z < -3 = fewer vehicles than expected.
- Validation: 4 walk-forward windows (Jul 2024 - Sep 2026), each predicted by a model trained only on earlier months.

How we got here (each version fixed a failure found in the previous one):

| Version | Median error | False alarms, all | False alarms, Kumbh | What broke |
|---|---|---|---|---|
| naive (seasonal) | 7.0% | 4.3% | 37.5% | - |
| v1 raw level | 4.8% | 3.9% | 43.8% | trees can't extrapolate the Kumbh surge |
| v2 base = last year x neighbour YoY | 5.3% | 3.1% | 11.2% | L&T Vadodara: own level fell 50% in Feb 2026, still compared to last year |
| v3 base = last month, neighbours capped at x2 | 4.5% | 3.6% | 46.2% | the cap removed real Kumbh surges (neighbours rose x2.2 median) |
| **v4 base = last month, established neighbours** | **4.5%** | **3.5%** | **7.5%** | - |

v4 also: Annual Pass cars 3.4% (naive 7.3%), zero-cash period 3.1%. p10-p90 coverage 76% (target 80%: bands a bit narrow).

Synthetic leakage (1,169 random plaza-class-months lose d% of vehicles for one month; models never see them):

| Leak | Model caught (z < -3) | Naive caught | Model: in that month's top 50 |
|---|---|---|---|
| 10% | 22% | 7% | 8% |
| 20% | 62% | 30% | 35% |
| 30% | 83% | 56% | 55% |

Atraila: no flag before the raid (as before: FASTag alone can't see it), no false flag in the Kumbh months,
and a strong flag in Aug 2026 (z = -9.5, four classes).

Known limit: the base follows last month, so a leak that starts and *stays* is flagged in its first month only.
Persistent step changes need their own check (P6 persistence, next step).

## Ranked list (`rank.py`)
Each plaza-month gets a label before ranking, because the biggest z-scores were not leakage:
- **outage**: every class fell >80% in one month (Shahjahanpur Aug 2026, Arjunalli Aug 2026+, Chechat Sep 2026):
  closure or suspended collection, an ops issue
- **pass_data**: Annual Pass trips >70% of car trips (99.9th pct = 0.64). Kaza Aug-Sep 2026: 97% "pass trips"
  while car revenue didn't move: an IHMCL pass-file error; its car series is excluded
- **regional**: 3+ leads in one PIU that month (e.g. Moradabad/Roorkee plazas in Aug 2026: Kanwar Yatra truck
  diversions): a shared event the neighbour model didn't fully cancel
- **lead**: the rest with z < -3, ranked by Rs gap = (expected - actual) x the series' usual fee (12-month median)
About 50-70 leads, 7-29 regional, 0-2 outages per month (Apr-Sep 2026), out of ~1,050 plazas scored.
