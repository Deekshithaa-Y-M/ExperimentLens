# Phase 12: Full Testing and Quality Engineering

## Implementation summary

Phase 12 adds repository-wide quality evidence, focused integration and performance
checks, frontend jsdom E2E/accessibility automation, static build validation, and
CI coverage for backend and frontend quality gates. Existing public APIs and the
legacy frontend remain unchanged.

## Genuine frontend quality gates

- `npm run lint` runs ESLint 9 against `calculator.js`, `frontend-quality.js`,
  and `run-tests.js`. It checks undefined names, unused values, modern JavaScript
  code-quality rules, quote/semicolon conventions, equality, and other configured
  code-quality/style violations.
- `npm run typecheck` runs TypeScript `allowJs`/`checkJs`/`noEmit` analysis using
  JSDoc types for the existing JavaScript. It is not a syntax-only check.
- `npm run test:quality-gates` creates temporary representative bad lint/type
  inputs and verifies both tools reject them.

## Test inventory

- Existing Jest unit, property, and explainability suites.
- New `frontend.quality.test.js`: legacy input-to-result/reset flow, invalid-result
  handling, labels, landmarks, live regions, keyboard order, focus declarations,
  and contrast declarations.
- New `backend/tests/test_phase12_quality.py`: analysis/report, blocked-report,
  CSV-to-analysis, finite export, and repeatable ingestion performance checks.
- Existing backend unit, property, ingestion, reliability, report, API, and
  release-assurance suites remain authoritative.

## Commands

```powershell
npm ci
npm test -- --runInBand
npm run test:unit -- --runInBand
npm run test:properties -- --runInBand
node run-tests.js
npm run test:e2e
npm run test:a11y
npm run test:performance
npm run lint
npm run typecheck
npm run build
npm run validate:static
npm run audit

$env:PYTHONPATH = "backend\src"
python -m pip install -e ".\backend[test,lint,api]" build
python -m pytest backend\tests -q
python -m pytest backend\tests --cov=experimentlens --cov-report=term-missing -q
python -m ruff check backend\src backend\tests
python -m mypy backend\src
Set-Location backend
python -m build --wheel --sdist
Set-Location ..
python -c "import experimentlens; assert experimentlens.__version__ == '0.1.0'"
```

## Coverage evidence
The final `pytest-cov` run passed 116 tests and reported **93% total statement
coverage** (1659 statements, 122 missed) under Python 3.12 on Windows.

## Final command evidence

- Frontend: 4 Jest suites and 64 tests passed; unit suite 15/15; property suite
  42/42; standalone runner 7/7.
- Frontend E2E: 2/2 active tests passed; accessibility: 3/3 active tests passed.
- Frontend performance: 10,000 calculations in 7.96 ms; peak |z| 3.381.
- Backend: 116 pytest tests passed; coverage suite 116/116 passed at 93%.
- Ruff: passed; mypy: no issues in 21 source files.
- Backend wheel/sdist: built successfully.
- Clean import: passed with `experimentlens.__version__ == "0.1.0"`.
- npm audit: 0 vulnerabilities.
- pip-audit: PASS for the exact pinned backend dependency set in
  `backend/constraints.txt`; no known vulnerabilities found.

## CI

`.github/workflows/ci.yml` runs backend tests, Ruff, mypy, package build, clean
import, and pip-audit across Python 3.10/3.11/3.12. It includes a frontend job
for npm ci, Jest, standalone tests, lint/type-check, static build, jsdom E2E,
accessibility automation, performance, and npm audit.

## Performance budgets

- Frontend: 10,000 calculations must complete in under 500 ms locally.
- Ingestion: 100-row fixture under 2 seconds and 10,000-row fixture under 5
  seconds normally. Coverage instrumentation raised observed 10,000-row time,
  so coverage runs use a 30-second guard; peak traced memory is capped at 64 MB.
  An observed 10,000-row run reached 15,647,112 bytes peak traced memory.

## Accessibility

Automated checks cover labels and names, landmarks, live regions, status/error
semantics, keyboard order, focus declarations, and contrast declarations.

Manual verification remains required for real screen-reader announcements,
measured text contrast, browser zoom/responsive behavior, touch targets, and
the absence of keyboard traps. This report does not claim assistive-technology
or WCAG certification.

## Backward compatibility

The existing strict API contracts, 422 envelope, report endpoints, canonical CSV
mapping, UTC/half-open window behavior, dataset hashing, reason codes, and
browser print-to-PDF workflow are preserved. The legacy UI is explicitly labeled
as non-authoritative.

## Remaining risks

- Real-browser Playwright/WebDriver automation is not installed; jsdom verifies
  static DOM behavior, but it is not a substitute for browser rendering.
- Physical contrast and screen-reader certification require a manual pass.
- The local environment can report only runtimes installed there; Python matrix
  execution is GitHub Actions configuration, not a claim of local matrix coverage.
