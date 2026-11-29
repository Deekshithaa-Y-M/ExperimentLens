# ExperimentLens Demo Script

## Scope statement

The legacy frontend in `index.html` is a browser-only educational calculator.
The scripted demonstration below uses the authoritative Python/FastAPI
implementation. No live deployment is assumed.

## Setup

```powershell
python -m pip install -e ".\backend[test,lint,api]"
$env:PYTHONPATH = "backend\src"
python -m uvicorn experimentlens.api:app --reload
```

Open `http://127.0.0.1:8000/docs`, or open `index.html` for the legacy
calculator only.

## 60-second walkthrough

1. **Health (5 seconds):** open `/health` and show `{"status":"ok"}`.
2. **Method (10 seconds):** explain that the API accepts two binary arm counts
   and a pre-registered analysis configuration.
3. **Valid analysis (25 seconds):** POST the sample payload below to
   `/api/v1/analyses`. The result distinguishes estimate, confidence interval,
   p-value, practical significance, and reliability.
4. **Invalid request (10 seconds):** change `success_count` to a fractional
   value and show the stable HTTP 422 `invalid_analysis_request` envelope.
5. **Report (10 seconds):** POST the same valid payload to `/api/v1/reports/json`
   and describe the in-memory, full-precision JSON report.

## Example input

```json
{
  "experiment_id": "synthetic-checkout-demo",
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

## Expected behavior

- HTTP 200 for a valid request.
- `analysis.control_rate` is `0.1`.
- `analysis.treatment_rate` is `0.15`.
- The response includes full-precision fields and a stable `reason_codes` list.
- The system may return a review/reliability status for planning and audit
  conditions; it does not silently convert that result into a guaranteed success.
- Malformed or invalid JSON returns HTTP 422.
- JSON bodies above the configured byte limit receive HTTP 413 with
  `request_too_large`.

The supplied payload is synthetic and is a demonstration of behavior, not a real
customer result.
