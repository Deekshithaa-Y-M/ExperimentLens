# ExperimentLens

ExperimentLens is an experiment-analysis system: a static browser dashboard
connected to a Python/FastAPI analysis service. The dashboard at the repository
root is the primary product experience. It does not calculate results on its
own; it sends validated experiment counts to the API and presents the returned
estimates, uncertainty, reliability review, explanation, and reports.

The original Kiro calculator remains available at
[`legacy/index.html`](legacy/index.html) as a separately labelled educational
tool. It is not the main dashboard and is not the authoritative analysis
surface.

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

Open <http://127.0.0.1:5173/>. Enter the assigned users, records received,
eligible users, and conversions for each arm, then select **Run ExperimentLens
analysis**. The pre-filled example values are synthetic and are not business
evidence. The result view separates estimates, confidence intervals, p-value,
practical threshold, reliability findings, and plain-language interpretation.
It also provides JSON and print-friendly HTML report downloads.

Expand **Advanced plan and reliability settings** when the experiment involves
multiple hypotheses, interim reviews, cross-group users, or a different
registration/stopping plan, non-even allocation, or a non-default metric/MDE
direction or confidence level. These settings change planning and the
backend's reliability audit; enter the actual plan rather than accepting the
examples by default.

If the API address changes, update **Analysis API → API base address**. Invalid
requests, unavailable APIs, and CORS/network errors are shown in the dashboard.
The browser sends experiment counts to the configured API. The API processes
requests in memory and does not persist experiment records. Do not send
confidential identifiers or datasets.

There is no HTTP CSV upload route. CSV ingestion is currently a Python service
function, not a feature of the dashboard. Native PDF export is not implemented;
use the HTML report's print feature if a printable copy is needed.

## What the status means

- **Confirmatory**: the API returned a confirmatory-mode analysis. Review its
  reliability findings, design assumptions, interval, and practical threshold
  before deciding what to do.
- **Exploratory**: the analysis is hypothesis-generating and does not issue a
  confirmatory verdict.
- **Blocked**: a data-quality or design check prevents a confirmatory
  conclusion. The returned estimates do not remove that block.
- **Review recommended**: a reliability warning needs attention. This can
  appear alongside an otherwise confirmatory-mode analysis.

A p-value is not the probability that a hypothesis is true. Statistical
significance does not by itself establish practical importance or causality.
See [`docs/statistical-specification.md`](docs/statistical-specification.md)
for the analysis contract.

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
Set-Location backend
python -m build --wheel --sdist
Set-Location ..
```

`npm run build` writes the static site to `dist\`, including the dashboard and
the separately labelled legacy page. The build updates only its named output
files and does not clear the whole output directory.

## Public hosting and current limitations

GitHub Pages can serve the static dashboard. It cannot run the Python API. A
public, working analysis therefore requires a separately deployed FastAPI API
with HTTPS, its production hostname in `EXPERIMENTLENS_ALLOWED_HOSTS`, and the
Pages website origin in `EXPERIMENTLENS_CORS_ALLOWED_ORIGINS`. The dashboard
will not use a local API as its default when opened on a public domain; enter
the deployed API address there or configure the static page's `data-api-base`
attribute after the API exists.

No public API host has been selected or deployed, and no credentials are
required by this local implementation. Do not deploy or publish backend data
without first reviewing the hosting choice, HTTPS, host/CORS settings, and
privacy requirements. Docker is unavailable in some development environments;
do not treat the container as tested unless the CI container build and health
smoke test passes.

The repository also contains [portfolio materials](docs/portfolio/README.md),
simulation notebooks, and synthetic example data. The example dataset is for
testing and demonstration only.
