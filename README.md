# NijamIQ

**Live Demo:** <https://deekshithaa-y-m.github.io/NijamIQ/>  
**Live API:** <https://nijamiq-api.onrender.com/docs> *(health check: `/health` — free tier wakes in ~50s after 15 min idle)*

NijamIQ (*Nijam* = truth/reality in Tamil + *IQ*) is a full-stack experiment-analysis system: a static browser dashboard connected to a Python/FastAPI statistical service. It analyzes A/B experiments (binary conversion and continuous metrics like revenue/AOV/latency), multi-arm A/B/C+ tests, and secondary guardrail metrics — with raw CSV upload, saved SQLite history, real anti-peeking tracking, optional API-key auth, and pre-generated JSON/HTML reports.

> **Note on internal naming:** The internal Python package stays `experimentlens` (and env vars keep the `EXPERIMENTLENS_*` prefix) for backwards compatibility with existing scripts and tests.

The original standalone calculator remains available at
[`legacy/index.html`](legacy/index.html) as a separately labelled educational
tool. It is not the main dashboard and is not the authoritative analysis
surface.

## What NijamIQ includes

- **Raw CSV upload (`POST /api/v1/ingestion/csv`)**: Deduplicates users, validates timezone-aware timestamps (auto-detecting the experiment window if omitted), detects cross-group contamination, and auto-fills all group counts in the UI.
- **2-arm binary conversion analysis (`POST /api/v1/analyses`)**: Wilson & Newcombe confidence intervals, two-proportion z-test with Fisher fallback, SRM check, power planning (with optional `planned_baseline_rate`), reliability audit, explicit verdict, and plain-English explanation.
- **Extended statistics (`backend/src/experimentlens/extended.py`)**:
  - Continuous metrics (`POST /api/v1/analyses/continuous` & `.../csv`) using Welch's t-test (e.g. revenue per user, AOV, time on site).
  - Multi-arm A/B/C+ tests (`POST /api/v1/analyses/multi-arm`) with omnibus chi-square + Holm-Bonferroni / Bonferroni / Benjamini-Hochberg correction.
  - Secondary guardrail checks (`POST /api/v1/analyses/guardrails`).
- **Persistence & anti-peeking (`storage.py`)**: Local SQLite stores every run plus pre-generated JSON & HTML reports (`GET /api/v1/reports/{run_id}/json` and `/html`), history listing/deletion (`GET/DELETE /api/v1/history`), and automatic `look_number` / `prior_looks` tracking with optional strict blocking.
- **Optional API-key auth**: Set `EXPERIMENTLENS_API_KEY` to protect `/api/v1/*` with `X-API-Key`, or leave empty for an open local/public demo.

## Run locally on Windows

The dashboard and API run as two local processes. Use two PowerShell windows.

### 1. Install and start the API

From the repository folder:

```powershell
Set-Location "C:\Users\Lenovo\OneDrive\Desktop\ab-test-calculator"
python -m pip install --constraint .\backend\constraints.txt -e ".\backend[test,lint,api]"
$env:PYTHONPATH = "backend\src"
$env:EXPERIMENTLENS_CORS_ALLOWED_ORIGINS = "http://127.0.0.1:5173"
python -m uvicorn experimentlens.api:app --reload
```

Keep this window open. The API health check is
<http://127.0.0.1:8000/health>. Interactive API documentation is at
<http://127.0.0.1:8000/docs>.

### 2. Serve the dashboard

In a second PowerShell window:

```powershell
Set-Location "C:\Users\Lenovo\OneDrive\Desktop\ab-test-calculator"
python -m http.server 5173
```

Open <http://127.0.0.1:5173/>. Upload a user-level CSV or enter counts manually, then select **Run NijamIQ analysis**. The pre-filled example values are synthetic and are not business evidence.

## Deployment (Render + GitHub Pages)

See [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) for the step-by-step guide using the included `render.yaml` blueprint (Python API) and GitHub Pages (static dashboard).

## What the status means

- **Confirmatory**: the API returned a confirmatory-mode analysis. Review its reliability findings, verdict, design assumptions, interval, and practical threshold before deciding what to do.
- **Exploratory**: the analysis is hypothesis-generating and does not issue a confirmatory verdict.
- **Blocked**: a data-quality or design check prevents a confirmatory conclusion. The returned estimates do not remove that block.
- **Review recommended**: a reliability warning needs attention alongside a confirmatory-mode analysis.

A p-value is not the probability that a hypothesis is true. Statistical significance does not by itself establish practical importance or causality. See [`docs/statistical-specification.md`](docs/statistical-specification.md) for the analysis contract.

## Quality validation

Frontend:

```powershell
npm ci
npm test -- --runInBand
npm run test:e2e
npm run test:a11y
npm run test:performance
npm run lint
npm run typecheck
npm run build
npm run validate:static
npm run audit
```

Backend:

```powershell
$env:PYTHONPATH = "backend\src"
python -m pytest backend\tests -q
python -m ruff check backend\src backend\tests
python -m mypy backend\src
```

Historical phase reports and manual browser test HTML files are archived in [`docs/archive/`](docs/archive/). Portfolio materials live in [`docs/portfolio/`](docs/portfolio/README.md).
