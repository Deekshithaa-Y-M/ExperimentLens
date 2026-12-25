# Phase 11 report-generation verification

## Deliverable summary

Phase 11 adds typed, deterministic HTML and JSON reports to the existing
ExperimentLens backend. Reports use the existing `AnalysisResult` and
`BinaryExperimentInput`; they do not recompute statistical decisions.

| Workstream | Status | Evidence |
|---|---|---|
| Typed report model/service | PASS | `backend/src/experimentlens/reports.py` |
| Dataset SHA-256 hash | PASS | Canonical counts/configuration; stable hash tests |
| 13-section print-friendly HTML | PASS | Semantic headings, tables, print CSS, HTML escaping |
| JSON export | PASS | Stable canonical JSON, null optional values, finite-value validation |
| API JSON/HTML routes | PASS | `POST /api/v1/reports/json`, `POST /api/v1/reports/html` |
| Native PDF | PASS AS NOT APPLICABLE | Native PDF intentionally omitted; print-friendly HTML is implemented and documented |
| Backward compatibility | PASS | Existing analysis routes/models remain unchanged |
| Documentation | PASS | Report contract and reproduction procedure in `backend/README.md` |

## Hash and timestamp contract

The SHA-256 input is canonical UTF-8 JSON containing arm counts and relevant
analysis configuration. Object keys are sorted, enum names are lowercase,
integers are decimal, and floats use normalized `.17g` strings with zero
canonicalized as `"0"`. Report timestamps and presentation formatting are
excluded.

The system does not separately record an analysis timestamp today; therefore
the report service writes the same ISO 8601 UTC value to analysis and report
timestamp fields unless an analysis timestamp is explicitly supplied. Fixed
timestamp inputs generate byte-stable JSON.

## Validation evidence

Baseline:

- Backend: `103 passed`
- Backend Ruff: passed
- Backend mypy: passed
- Backend build: wheel and sdist built successfully
- Baseline npm test: dependency baseline failed because `node_modules` was absent

Final:

- `python -m pytest backend/tests/test_reports.py backend/tests/test_api.py -q`: `22 passed`
- `python -m pytest backend/tests -q`: `110 passed`
- `python -m ruff check backend/src backend/tests`: passed
- `python -m mypy backend/src`: passed
- `python -m build --wheel --sdist`: wheel and sdist built successfully
- `npm test -- --runInBand`: `3` suites, `59` tests passed
- `npm run test -- --runInBand`: `3` suites, `59` tests passed
- `npm install`: `332` packages audited, `0` vulnerabilities

The existing frontend has no lint, typecheck, or build scripts in
`package.json`; no unimplemented script was claimed as passing.

## Remaining limitation

Native PDF generation is intentionally deferred because this repository has no
existing PDF dependency or PDF service. The supported export behavior is
deterministic HTML with print CSS and browser print-to-PDF. This is
documented, not represented as native PDF support.
