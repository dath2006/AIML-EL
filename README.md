# TollGuard AI

**Evidence-driven detection of toll revenue leakage on Indian national highways.**

TollGuard AI learns what each toll plaza's FASTag traffic *should* look like, from its own history and its neighbouring plazas. It flags plaza-months where recorded traffic falls well below that expectation and turns each flag into a case file an auditor can act on. It uses only public data.

> It produces **leads, not accusations**. Every flag is a prioritised starting point for a human audit, and the case file lists the benign explanations (outage, event, data error) next to the evidence.

---

## Why this exists

Toll leakage (vehicles passed through unrecorded, cash collections marked "exempt", parallel software) is hard to see in a plaza's own totals. Traffic also moves for innocent reasons: festivals, new bypasses, road works, the FASTag Annual Pass, plazas converting to barrier-less tolling.

A raw "traffic dropped" alert would fire constantly. TollGuard AI is built around removing those false alarms first, so that what remains is worth an auditor's time.

## What it does

- **Builds a clean plaza panel** (1,325 plazas, 57 months, Jan 2022 to Sep 2026, 6 vehicle classes) from public IHMCL reports.
- **Forecasts expected traffic** per plaza, vehicle class and month with a walk-forward LightGBM quantile model (p10 / p50 / p90) that uses neighbouring plazas as a control group.
- **Scores and labels** each plaza-month as `lead`, `regional`, `outage`, `pass_data` or `normal`, and ranks leads by rupee exposure.
- **Serves an auditor workbench**: ranked queue, plaza drill-down, per-class evidence, neighbour comparison, and a decision log.

## Results at a glance

Validated walk-forward over four windows (Jul 2024 to Sep 2026); each window is predicted by a model trained only on earlier months. Full detail in [`docs/data_findings.md`](docs/data_findings.md).

| Metric | Naive seasonal baseline | TollGuard model |
|---|---|---|
| Median forecast error | 7.0% | **4.5%** |
| False alarms during Maha Kumbh (Feb 2025) | 37.5% | **7.5%** |
| Synthetic 30% leak caught (z < -3) | 56% | **83%** |
| Synthetic 20% leak caught | 30% | **62%** |
| Synthetic 10% leak caught | 7% | **22%** |

Limits, stated plainly:

- FASTag data alone **cannot** see a leak that was already steady before the data starts. It sees changes. A leak that starts and stays is flagged in its first month only.
- Cash and exempt traffic are not in the public data.
- The p10-p90 band covers 76% of outcomes against an 80% target, so the bands are slightly narrow.

## How it works

```
IHMCL PDFs ──► parse ──► panel ──► geocode + neighbours ──► LightGBM forecast ──► rank & label ──► API ──► React UI
 (raw)        scripts/    plaza×month×class   NHAI/OSM          p10/p50/p90, z       lead/regional/     FastAPI   auditor
                                                                                      outage/...                   workbench
```

1. **Parse** the monthly FASTag vehicle-class reports and Annual Pass reports.
2. **Panel**: merge spelling variants into stable plaza IDs (`P0000`...), subtract Annual Pass trips from car counts, and mark the 7 plazas that move to MLFF.
3. **Geocode** every plaza (NHAI GPS where available, OSM and village fallback) and pick up to 8 neighbours within 120 km.
4. **Forecast**: the model predicts the deviation from a base of *last month × the median same-month change at established neighbours*. This lets a regional surge pass through the base instead of being flagged.
5. **Score**: `z = (actual - p50) / ((p90 - p10) / 2.563)`. `z < -3` means fewer vehicles than expected.
6. **Label and rank**: separate outages, Annual Pass file errors and regional events from real leads, then rank by rupee gap.

### Audit priority (0-100)

| Weight | Component |
|---|---|
| 50% | Exposure: percentile of rupee gap among the month's leads |
| 25% | Anomaly strength: z beyond -3, capped at -10 |
| 15% | Recurrence: months flagged in the previous six |
| 10% | Evidence quality: location precision, at least 3 neighbours |

Regional clusters are scaled by 0.6. The weights live in `backend/app/store.py`.

## Repository layout

```
.
├── backend/            FastAPI service
│   ├── app/main.py       routes
│   ├── app/store.py      loads parquet, derives priority + case files
│   ├── app/reviews.py    auditor decisions (SQLite)
│   └── tests/            API tests
├── frontend/           React 18 + Vite, plain CSS
│   └── src/pages/        Home, Queue, Plazas, Plaza, Case, Reviews, Method
├── scripts/            data pipeline (run in order, see below)
├── data/
│   ├── raw/              IHMCL PDFs, NHAI mirror snapshot, OSM, geocode cache
│   └── processed/        parquet outputs the app reads
├── docs/data_findings.md   sources, validation, back-test, model history
└── requirements.txt    pipeline dependencies
```

## Quick start

Requires Python 3.11+ and Node 18+. The repo already includes `data/processed/`, so you can run the app without re-running the pipeline.

```bash
# 1. Install
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt -r backend/requirements.txt
npm --prefix frontend install

# 2. Development: run both in separate terminals (Vite proxies /api to :8000)
.venv/bin/python -m uvicorn backend.app.main:app --reload --port 8000
npm --prefix frontend run dev
# open http://localhost:5173
```

**Single-server mode:**

```bash
npm --prefix frontend run build
.venv/bin/python -m uvicorn backend.app.main:app --port 8000
# open http://localhost:8000 (FastAPI serves frontend/dist)
```

**Tests:**

```bash
.venv/bin/python -m pytest -q backend/tests
```

> On Windows, use `.venv\Scripts\python` in place of `.venv/bin/python`.

## Reproducing the pipeline

Run from the project root, in order. Each step reads the previous step's output.

| Step | Command | Output |
|---|---|---|
| 1 | `python -I scripts/parse_ihmcl.py data/raw/ihmcl data/processed/fastag_vc_monthly.parquet` | raw FASTag table |
| 2 | `python -I scripts/parse_annual_pass.py data/raw/ihmcl/annual_pass data/processed/annual_pass_monthly.parquet` | Annual Pass trips |
| 3 | `python -I scripts/build_panel.py` | `plazas.parquet`, `panel.parquet` |
| 4 | `python -I scripts/geocode_plazas.py` | `plazas_geo.parquet`, `neighbours.parquet`, `rates.parquet` |
| 5 | `python -I scripts/check_confounders.py` | false-alarm check (prints only) |
| 6 | `python -I scripts/forecast.py` | `scores.parquet` and validation printout |
| 7 | `python -I scripts/rank.py` | `ranked.parquet` |

The backend reads `data/processed/` by default. Set `TOLLGUARD_DATA=/path/to/dir` to point it elsewhere.

## API

Interactive docs are at `/docs` (Swagger) when the backend is running.

| Endpoint | Returns |
|---|---|
| `GET /api/stats` | Headline numbers for the latest scored month |
| `GET /api/months` | Flags per label and rupee gap, per scored month |
| `GET /api/queue` | Ranked audit queue. Params: `month`, `label` (`lead` / `regional` / `outage` / `normal` / `all`), `sort` (`priority` / `exposure` / `z` / `name`), `q`, `ro`, `limit`, `offset` |
| `GET /api/queue/counts` | Counts per label for the same filters |
| `GET /api/plazas?q=` | Plaza registry |
| `GET /api/plazas/{id}` | Plaza profile: neighbours, rates, flag history |
| `GET /api/plazas/{id}/series?cls=ALL` | Recorded vs expected paid vehicles per month |
| `GET /api/plazas/{id}/case/{YYYY-MM}` | Case file: priority breakdown, observed / unexplained / confirmed amounts, per-class evidence, neighbour comparison, next steps |
| `PUT /api/reviews/{id}/{YYYY-MM}` | Record an auditor outcome |
| `GET /api/reviews` | All decisions with counts |
| `GET /api/map?month=` | Plaza coordinates with labels |

Auditor outcomes: `open`, `in_review`, `confirmed_discrepancy`, `legitimate_exception`, `data_quality`, `inconclusive`. They are stored in `backend/reviews.sqlite3` (git-ignored).

Example:

```bash
curl "http://localhost:8000/api/queue?label=lead&sort=exposure&limit=5"
```

## Data sources

All public, no login required.

| Data | Source |
|---|---|
| FASTag by plaza × month × vehicle class | IHMCL "VC Wise Monthly ETC FASTag Data", https://ihmcl.co.in/etc-transaction-reports/ |
| Annual Pass trips by plaza × month | Same IHMCL page (Aug 2025 to Sep 2026) |
| Coordinates, official rates, project type | NHAI RajMargyatra via the community mirror [ForceGT/india-toll-plazas](https://github.com/ForceGT/india-toll-plazas) (snapshot 2026-07-07). Not an official NHAI product. |
| Fallback coordinates | OpenStreetMap toll booths (ODbL) and Nominatim geocoding |

## Tech stack

**Data and ML:** Python, pandas, pdfplumber, LightGBM, scikit-learn, PyArrow
**Backend:** FastAPI, Pydantic, SQLite
**Frontend:** React 18, React Router, Chart.js, Vite

## Status and roadmap

This is the `version-1` branch of a research prototype.

- Persistence check for step changes that start and stay (the model's known blind spot)
- An event calendar (Kumbh, Kanwar Yatra) to cut regional false alarms further
- Wider prediction bands to reach the 80% coverage target
- Rate-based fee check: 37 plazas fall outside 0.5-1.2× the official rate in some class and need review

## Acknowledgements

Traffic data from IHMCL. Plaza coordinates and rates from NHAI RajMargyatra through the ForceGT mirror. Map data © OpenStreetMap contributors.
