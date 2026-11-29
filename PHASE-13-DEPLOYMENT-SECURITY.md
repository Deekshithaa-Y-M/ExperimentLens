# Phase 13: Deployment and Security Hardening

## Scope and actual capabilities

The backend is a FastAPI in-memory statistical API. It has no HTTP file-upload
route and no persistent database or analytics store. CSV support is the existing
Python `experimentlens.ingestion.ingest_csv` interface. Report downloads are
generated in memory. The legacy frontend remains a static educational calculator;
it performs calculations in the browser and does not transmit form values.

## Changes

- Added validated runtime configuration in `backend/src/experimentlens/config.py`.
- Added request-body limits for POST/PUT/PATCH requests, safe host validation,
  optional allowlisted CORS, security headers, and redacted 413/500 behavior.
- Added bounded in-memory CSV ingestion via `max_bytes` (10 MiB default).
- Centralized report filenames and restricted them to ASCII basenames.
- Added a non-root production Docker image, `.dockerignore`, Compose, health
  check, read-only-friendly local configuration, and `.env.example`.
- Added visible frontend privacy notice and deployment privacy documentation.
- Added focused configuration, size-boundary, filename, logging, and header tests.
- Added ASGI receive-stream byte enforcement and UTF-8 bounded CSV stream reads.
- Replaced CORS prefix checks with parsed-origin validation.
- Added pinned API-extra installation to the production container and a
  fail-safe container health smoke cleanup in CI.
- Replaced frontend syntax-only lint/type scripts with ESLint and TypeScript
  `allowJs/checkJs/noEmit`; added negative validation samples.
- Updated CI with test gate, container smoke build, dependency audits, and
  Gitleaks secret scanning.

## Limits and behavior

| Limit | Default | Boundary |
|---|---:|---|
| JSON request body | 1 MiB | below/exact: normal validation; above: HTTP 413 |
| CSV ingestion | 10 MiB | exact boundary accepted; above rejected |

Oversized JSON is identified only by the stable `request_too_large` code.
Oversized CSV raises `UnreadableInputError` as a bounded, non-persistence
ingestion failure. Server request and graceful-shutdown timeouts are configured
in the Uvicorn container command.
JSON bodies are checked both from `Content-Length` and actual ASGI receive
chunks. CSV boundaries are measured as UTF-8 bytes for seekable and
non-seekable text streams.

## Privacy and retention

- Legacy frontend values remain in the browser and are not sent or persisted.
- API request payloads and generated reports remain in memory.
- CSV ingestion normalizes and summarizes in memory and does not persist rows.
- Application logs contain route, status, request ID, outcome, and duration,
  but never raw payloads or credentials.
- No analytics, database, uploaded-file storage, authentication provider,
  secret manager, or third-party proxy is enabled by repository code.
- Users should avoid entering confidential identifiers or datasets. A third-party
  host, CDN, proxy, or provider may have operational retention controls outside
  repository configuration and is not claimed here.

## Evidence

Baseline:
- Frontend Jest: 64/64 passed; standalone: 7/7 passed.
- Backend: 116/116 pytest passed; Ruff and mypy passed.
- Package wheel/sdist and clean import passed.
- npm audit: 0 vulnerabilities; pip-audit: no known vulnerabilities.
- Baseline lint/type scripts were syntax-only and were identified as the Phase 12
  corrective prerequisite, not genuine quality gates.

Final:
- Frontend Jest: 64/64 passed.
- Standalone runner: 7/7 passed.
- Frontend lint, type-check, static build/validation, E2E, accessibility, and
  performance: passed.
- Negative lint/type gate samples: passed.
- Backend pytest: 130/130 passed.
- Ruff: passed; mypy: passed for 22 source files.
- Wheel/sdist and clean import: passed.
- npm audit: 0 vulnerabilities.
- pip-audit: no known vulnerabilities.

## Deployment and HTTPS

Docker and Docker Compose configuration is reproducible locally. HTTPS must be
terminated by an authorized reverse proxy or hosting boundary. Forwarded-host
and origin trust must match `EXPERIMENTLENS_ALLOWED_HOSTS` and CORS settings.
No self-signed production certificate or public deployment is included.

## Completion checklist

| Gate | Status | Evidence |
|---|---|---|
| Baseline/final tests | PASS | Baseline and final pytest/Jest evidence above |
| Lint/type/build/static/import | PASS | Real ESLint/TypeScript, package build, import passed |
| Dependency audits | PASS | npm audit 0; pip-audit no known vulnerabilities |
| Secret scan | NOT RUN locally / CI configured | Gitleaks is configured in CI; no local Gitleaks binary available |
| Redacted 500 and privacy logs | PASS | Existing tests plus focused logging/header tests |
| Request/CSV boundaries | PASS | 413 and CSV boundary tests passed |
| CORS origin parsing | PASS | Positive HTTPS/loopback and negative lookalike tests passed |
| Filename safety | PASS | Traversal/header/control/unicode/reserved-name tests passed |
| Docker build/runtime | NOT RUN locally | Docker executable unavailable locally; CI build and health smoke are configured |
| HTTPS/public deployment | NOT DONE / instructions PASS | No authorized target, credentials, or target deployment |
| API/report/CSV compatibility | PASS | 130 backend tests and 64 frontend tests passed |
| Documentation | PASS | README, backend README, TESTING, and this report agree |
| Final CI-equivalent local checks | PASS with NOT RUN exceptions | Docker and local secret tool unavailable |
