# ExperimentLens statistical core

This package implements the Version 1 two-arm binary experiment contract in
`docs/statistical-specification.md`. It contains typed models, validation and
SRM gates, Wilson/Newcombe intervals, z-test/Fisher method selection, power
planning, deterministic analysis decisions, and the FastAPI analysis/report
routes. The repository-root static dashboard is the primary user interface and
calls this API. The original JavaScript calculator is retained separately at
`legacy/index.html` and is not the authoritative analysis surface.

The Phase 5 API boundary is implemented in `experimentlens.api`:

```powershell
python -m pip install --constraint .\backend\constraints.txt -e ".\backend[test,lint,api]"
$env:PYTHONPATH = "backend\src"
python -m uvicorn experimentlens.api:app --reload
```

`POST /api/v1/analyses` accepts a strict JSON request containing `experiment_id`,
`control`, `treatment`, and an optional `config`. Each arm requires assignment,
received-record, eligible, and success counts. `config.mode` is `confirmatory` or
`exploratory`; `mde_type` is currently `absolute`, and all other plan fields have
documented defaults. The response separates the full-precision `analysis` payload
from stable machine-readable `reason_codes`. No display rounding is performed at
the API boundary.

Invalid JSON, schema violations, and domain validation failures return HTTP 422 with
an `invalid_analysis_request` error object and structured details. A valid but
unreliable experiment returns HTTP 200 with `analysis_status = "blocked"` and
`verdict = "cannot_analyze"`; it is never converted into a successful result.
`GET /health` returns `{"status": "ok"}`. `GET /ready` reports process readiness
and `GET /version` reports the package version. `GET /metrics` returns process-local
aggregate request and analysis counters, selected-method and warning-code
frequencies, and aggregate request duration. It does not retain request payloads,
identifiers, or credentials and resets when the process restarts. None of these
operational endpoints evaluates an experiment. Persistence, authentication, and
frontend migration remain deferred.

The backend's tested dependency set is constrained in
`backend/constraints.txt`. The constraints file pins the direct and transitive
packages used by the declared test, lint, and API extras for the supported Python
versions. Regenerate it after dependency changes by reviewing a complete
`python -m pip freeze --all` from the target environment, retaining only
backend requirements, then rerun the full matrix checks. The machine-readable
release evidence is in `release-manifest.json`; its `source_revision` is filled
by a release process when an artifact is built from a commit.

CI tests Python 3.10, 3.11, and 3.12 using the constraints file, runs the
complete test/lint/type/build checks, verifies importability, and installs
`pip-audit` before auditing `constraints.txt` on Python 3.12.
Audit findings must be triaged
before release: upgrade the constrained package, document a narrowly scoped
exception with owner and expiry, or stop the release. The repository has no
deployment target, so package validation is not a rollback rehearsal.

## Deployment limits

The production image installs `experimentlens[api]` and pins dependencies from
`constraints.txt`. JSON POST/PUT/PATCH bodies are limited to
`EXPERIMENTLENS_MAX_REQUEST_BYTES` (1 MiB default). The ASGI boundary checks
`Content-Length` early and also counts bytes received from the ASGI body stream,
so exact-limit bodies succeed and chunked or headerless bodies above the limit
receive the stable HTTP 413 `request_too_large` envelope before analysis.

CSV ingestion defaults to `EXPERIMENTLENS_MAX_CSV_BYTES` (10 MiB). The limit is
measured in UTF-8 bytes for strings, paths, and seekable or non-seekable text
streams. Oversized streams are rejected while reading rather than accumulated
unbounded. No HTTP CSV upload route is implemented.

CORS entries are parsed as origins. HTTPS origins are allowed. HTTP is allowed
only for the exact `localhost` hostname or loopback IP addresses, including
loopback IPv4/IPv6 forms. Credentials, paths, query strings, fragments, and
non-HTTP(S) schemes are rejected.

## Raw CSV ingestion

The reusable ingestion layer is in
`experimentlens.ingestion`, with typed models in `dataset_models.py` and value
validators in `dataset_validation.py`. The canonical CSV columns are
`user_id`, `group`, `converted`, and `timestamp`; `revenue`, `device`, `country`,
`traffic_source`, and `pre_experiment_value` are optional. Unknown columns are
preserved and reported as informational issues. A `DatasetSchema` can map
alternative source names:

```python
schema = DatasetSchema(
    required_columns=("id", "arm", "outcome", "at"),
    user_id_column="id",
    group_column="arm",
    conversion_column="outcome",
    timestamp_column="at",
)
config = DatasetConfig(start, end, schema=schema)
result = ingest_csv(file_like_object, config)
```

Timestamps must include an explicit timezone and are normalized to UTC. The
registered interval is `[experiment_start, experiment_end)`. Only literal
`0`/`1` conversion values are accepted. Duplicate users are reported as
blocking and excluded from eligible units; users occurring in both groups are
reported separately, categorized as `cross_group`, and excluded from both arms.
Exclusion categories are mutually exclusive **row-based** counts. Their sum
always equals `rows_excluded`; the precedence is missing, invalid,
outside-window, duplicate, then cross-group. Arm-level `excluded_count` and
`exclusion_rate` include contamination rows and use
`excluded_count / records_received` (or `None` when no records were received).
Assignment counts remain unique valid in-window users before conversion
filtering, so they can be passed to the Phase 3 SRM logic.
`result.summary.to_arm_counts()` returns the two compatible `ArmCounts` values.
Ingestion does not calculate a statistical verdict.

Run ingestion tests with:

```powershell
$env:PYTHONPATH = "backend\src"
python -m pytest backend\tests\test_ingestion.py backend\tests\test_dataset_validation.py -q
```

The current implementation is CSV-only, keeps normalized records in memory, and
does not persist uploads or implement a file-upload HTTP endpoint.

## Report generation

`experimentlens.reports.ReportGenerationService` generates a report only from
an existing `BinaryExperimentInput` and `AnalysisResult`; it does not recompute
the statistical analysis or derive decisions from display values. The service
returns typed JSON data and a semantic print-friendly HTML artifact. Native PDF
is not implemented; HTML includes print CSS and can be printed by a local
browser. This is a print fallback, not native PDF export.

The JSON export uses report format `1.0`, application/package version
`0.1.0`, the analysis specification/method version, ISO 8601 UTC timestamps,
and a SHA-256 dataset hash. Analysis and report timestamps use the existing
system semantics: if no separate analysis timestamp is supplied, both fields
carry the same UTC report generation timestamp.

The hash input contains the stable experiment identifier, arm assignment,
received, eligible, success, exclusion, missing, invalid, duplicate, valid,
and cross-group counts, plus the relevant configuration. It excludes report
timestamps, report version, and presentation formatting. Canonicalization is
UTF-8 JSON with sorted object keys, decimal integers, lowercase enum names,
and platform-independent float strings produced with `.17g`; zero floats are
canonicalized as `"0"`. Use `dataset_hash(experiment)` and
`verify_dataset_hash(experiment, expected_hash)` to verify a report.

The public report routes accept the existing strict `AnalysisRequest` body:

- `POST /api/v1/reports/json` returns `application/json` with an attachment
  filename such as `experimentlens-report-api-example.json`.
- `POST /api/v1/reports/html` returns print-friendly `text/html` with an HTML
  download filename.
- Invalid inputs use the existing HTTP 422 `invalid_analysis_request`
  contract; unexpected internal errors use the existing redacted HTTP 500
  contract.

Machine-readable fields preserve existing full precision. HTML display values
use six significant digits only; rounding never affects stored values,
conclusions, or JSON decisions. Undefined values are JSON `null`.
Non-finite report values are rejected before serialization.

The HTML report contains experiment overview, dataset summary, experiment
configuration, data-quality audit, methodology, metrics, confidence intervals,
p-values, power, reliability warnings, decision, limitations, and
reproducibility metadata. Data-quality blocks appear before favorable statistical
interpretation and preserve the existing blocked verdict.

Run report tests with:

```powershell
$env:PYTHONPATH = "backend\src"
python -m pytest backend\tests\test_reports.py backend\tests\test_api.py -q
python -m ruff check backend\src backend\tests
python -m mypy backend\src
```

Example valid request:

```json
{
  "experiment_id": "checkout-button-2026-10",
  "control": {
    "assignment_count": 1000,
    "records_received": 1000,
    "eligible_count": 1000,
    "success_count": 100
  },
  "treatment": {
    "assignment_count": 1000,
    "records_received": 1000,
    "eligible_count": 1000,
    "success_count": 150
  },
  "config": {"mode": "confirmatory", "mde_value": 0.02}
}
```

The response contains `analysis.analysis_status`, `analysis.verdict`,
`analysis.warnings`, full-precision rates/effects/intervals/p-values, and
`reason_codes`, for example `["confirmatory_interpretation",
"statistically_significant", "method_two_proportion_z"]`.

Every successful analysis also contains `analysis.explanation`. It is a
plain-English, UI-ready contract with separate fields for what happened,
the estimated difference, uncertainty, statistical significance, practical
significance, warning explanations, next steps, a "why this conclusion?"
summary, and a terminology glossary. The wording intentionally says what the
data support rather than claiming that treatment caused the observed result.
P-values are described as incompatibility with the tested no-difference model,
not as probabilities that hypotheses are true; confidence intervals describe
estimate precision, not the probability that one realized interval contains a
parameter.

The explanation warning list combines the quality warnings and reliability-audit
findings without duplicate reason codes. Each entry includes its code, category,
severity, blocking status, meaning, evidence, and remediation. Blocked results
name the actual blocking findings and do not issue a confirmatory conclusion.
Exploratory results are explicitly hypothesis-generating; underpowered results
recommend collecting the planned sample and do not treat non-significance as
evidence of no effect. Statistical significance is separate from practical
significance, and neither establishes causality beyond the design and its
assumptions.

A blocked result still returns a structured analysis response:

```json
{
  "analysis": {
    "analysis_status": "blocked",
    "reliability": "blocked",
    "verdict": "cannot_analyze",
    "warnings": [{"code": "srm_failure", "severity": "blocking"}]
  },
  "reason_codes": ["data_quality_blocked", "srm_failure", "cannot_analyze"]
}
```

An invalid request returns HTTP 422 without running analysis:

```json
{
  "error": {
    "code": "invalid_analysis_request",
    "message": "Request validation failed",
    "details": [{"location": ["control", "success_count"], "message": "...", "type": "..."}]
  }
}
```

### Operational behavior

Runtime configuration is validated at process startup:

- `EXPERIMENTLENS_MAX_REQUEST_BYTES` (default `1048576`, range `1024`-`16777216`)
  limits POST/PUT/PATCH JSON bodies at the ASGI boundary.
- `EXPERIMENTLENS_MAX_CSV_BYTES` (default `10485760`, range `1024`-`104857600`)
  limits `experimentlens.ingestion.ingest_csv` supported string, stream, and path inputs.
- `EXPERIMENTLENS_ALLOWED_HOSTS` defaults to `localhost,127.0.0.1,testserver`;
  production deployments must replace it with approved hostnames.
- `EXPERIMENTLENS_CORS_ALLOWED_ORIGINS` is empty by default. When set, entries
  must be HTTPS origins or loopback HTTP origins.

Malformed values fail startup with an actionable, non-sensitive configuration
error. Oversized request bodies return HTTP 413
`{"error":{"code":"request_too_large","message":"Request body exceeds the configured size limit."}}`.
Unexpected errors remain redacted HTTP 500 responses. The API adds
`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
`Referrer-Policy: no-referrer`, a restrictive Content-Security-Policy, and
`Cache-Control: no-store`. The interactive API docs receive a route-specific
policy allowing their required jsDelivr assets and the FastAPI favicon;
print-friendly HTML reports receive a style-only exception for their inline
print stylesheet. Other API responses retain `default-src 'none'`.

The HTTP API has no file-upload route. Raw CSV ingestion is in-process and
memory-only; no CSV, request payload, or experiment identifier is persisted.

The API emits structured boundary logs through the `experimentlens.api` logger.
Events include `request_started`, `request_completed`, validation failures,
blocked analyses, and unexpected internal failures. Logs contain a generated
or validated `request_id`, route, status, outcome, and duration; request
payloads, experiment identifiers, and credentials are not logged. A caller may
provide an `X-Request-ID` containing up to 64 alphanumeric, period, underscore,
or hyphen characters.

Malformed or domain-invalid requests return the stable HTTP 422 error shape
above. Unexpected internal failures return HTTP 500 with
`internal_analysis_error` and do not expose stack traces or implementation
details. The analysis workflow remains in-memory and stateless, so repeated
requests with the same input produce the same serialized result.

### Reliability audit

Each analysis includes a deterministic `reliability_audit` with typed findings,
stable `audit_reason_codes`, checked categories, evidence, and remediation.
Finding severities are `info`, `warning`, and `blocking`; any blocking finding
sets audit reliability to `blocked`, while warnings set it to
`review_recommended`. Duplicate assignments, confirmatory cross-group
contamination, exclusion failures, and blocking SRM failures are blocking.
SRM deviation above the configured warning threshold without a blocking
p-value is review-recommended. Underpowered or unavailable planning is
reported separately and does not become a data-quality block.

Version 1 audits multiplicity and stopping controls but does not implement
multiple-comparison correction or sequential inference. More than one
confirmatory hypothesis without a declared adjustment, unauthorized interim
looks, optional stopping, unsupported stopping rules, or missing
pre-registration are blocking. Exploratory multiplicity and interim looks are
reported as review findings and never receive a confirmatory verdict.

`excluded_count` is the total policy-exclusion numerator and must include the
missing, invalid, and duplicate category counts. SRM always uses assignment
counts. For non-1:1 allocation, planning searches integer arm-size pairs and
checks planned two-sided normal-approximation power; planning unavailability
leaves valid descriptive/statistical results available while marking design
status unavailable.

`metric_direction` describes which conversion-rate direction is better, while
`mde_direction` describes the pre-registered practical effect being tested; they
are intentionally independent. `valid_count` defaults to `eligible_count` for
backward-compatible construction and may be supplied explicitly when raw valid
records and eligible units differ. The non-1:1 planner uses a maximum total
search bound of 2,000,000 and an allocation tolerance of one unit divided by
the candidate total; both are included in planning metadata.

From the repository root:

```powershell
python -m pip install --constraint .\backend\constraints.txt -e ".\backend[test,lint,api]" build
$env:PYTHONPATH = "backend\src"
python -m pytest backend\tests -q
python -m pytest backend\tests --cov=experimentlens --cov-report=term-missing -q
python -m ruff check backend\src backend\tests
python -m mypy backend\src
Set-Location backend
python -m build --wheel --sdist
Set-Location ..
python -c "import experimentlens; assert experimentlens.__version__ == '0.1.0'"
```

The release boundary and CI quality gates are documented in
`PHASE-7-RELEASE-READINESS.md`.
