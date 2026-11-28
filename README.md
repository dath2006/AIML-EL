# TollGuard AI

Evidence-driven detection of toll revenue leakage. The data pipeline in `scripts/` (see `docs/data_findings.md`)
builds the plaza panel, LightGBM forecasts and the ranked list in `data/processed/`. The app on top of it has two parts:

- `backend/`: FastAPI. Serves the ranked audit queue, plaza drill-down, evidence case files and auditor decisions.
- `frontend/`: React 18 + Vite, plain CSS ("paperwork" style). Command centre, audit queue, case file, plazas, decisions, method.

## Run

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt -r backend/requirements.txt
npm --prefix frontend install
```

Development (two terminals; Vite proxies `/api` to port 8000):

```bash
.venv/bin/python -m uvicorn backend.app.main:app --reload --port 8000
npm --prefix frontend run dev
```

Then open http://localhost:5173.

Single server: run `npm --prefix frontend run build`, then start uvicorn. It serves `frontend/dist` at http://localhost:8000.

Tests: `.venv/bin/python -m pytest -q backend/tests`

## API

| Endpoint | What it returns |
|---|---|
| `GET /api/stats` | headline numbers for the latest scored month |
| `GET /api/months` | flags per label and rupee gap, per scored month |
| `GET /api/queue?month=YYYY-MM&label=lead&sort=priority&q=&ro=&limit=&offset=` | ranked audit queue |
| `GET /api/queue/counts` | counts per label for the same filters |
| `GET /api/plazas?q=` / `GET /api/plazas/{id}` | plaza registry / profile with neighbours, rates, flag history |
| `GET /api/plazas/{id}/series?cls=ALL` | recorded vs expected paid vehicles per month |
| `GET /api/plazas/{id}/case/{YYYY-MM}` | case file: priority breakdown, observed / unexplained / confirmed amounts, per-class evidence, neighbour comparison, next steps |
| `PUT /api/reviews/{id}/{YYYY-MM}` | record an auditor outcome (SQLite, `backend/reviews.sqlite3`) |
| `GET /api/reviews` | all decisions with counts |
| `GET /api/map?month=` | plaza coordinates with labels |

## Audit priority (0-100)

50% exposure (percentile of rupee gap among the month's leads) + 25% anomaly strength (z beyond -3, capped at -10)
+ 15% recurrence (months flagged in the previous six) + 10% evidence quality (location precision, at least 3 neighbours).
Regional clusters are scaled by 0.6. Weights live in `backend/app/store.py`.

A flag is a reason to investigate, not proof of loss. Losses become "confirmed" only through an auditor decision.
