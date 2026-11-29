# ExperimentLens Portfolio

ExperimentLens is a two-arm binary-experiment analysis and reporting system.
The implementation and evidence in this portfolio come from this repository;
unverified external deployment and recording claims are not made.

## Reviewer links

- [Technical report](technical-report.md)
- [Architecture diagram](architecture.mmd)
- [Simulation notebook](../../notebooks/experimentlens_simulation.ipynb)
- [Synthetic example data](../../data/examples/README.md)
- [Demo script](demo-script.md)
- [Presentation](presentation.html)
- [Personal explanation draft](personal-explanation.md)
- [References](references.md)

## What is implemented

The authoritative statistical implementation is the Python package in
`backend/src/experimentlens/`. It provides binary-experiment validation,
Wilson/Newcombe intervals, z-test/Fisher selection, SRM and data-quality gates,
power planning, reliability audits, JSON/HTML reports, and a FastAPI boundary.
The JavaScript calculator in `calculator.js` is retained as a legacy educational
frontend, not as the authoritative interpretation surface.

## Run locally

```powershell
npm ci
npm test -- --runInBand
python -m pip install -e ".\backend[test,lint,api]"
$env:PYTHONPATH = "backend\src"
python -m uvicorn experimentlens.api:app --reload
```

Open `http://127.0.0.1:8000/docs` for API documentation or open `index.html`
for the legacy static calculator.

## Verification status

Test and quality evidence must be read from the repository reports and CI
configuration. No live deployment, public hosted asset, or recorded video is
claimed. Docker is marked separately in the technical report and final checklist.
