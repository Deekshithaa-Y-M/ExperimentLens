# Property-Based Testing for A/B Test Calculator

This document describes the property-based tests for input validation, conversion rate calculation, z-score calculation, and confidence calculation.

## Test Files

- `calculator.properties.test.js` - Jest/fast-check tests (requires Node.js and npm)
- `test-runner.html` - Browser-based test runner for input validation (no dependencies required)
- `test-confidence.html` - Browser-based test runner for confidence calculation (no dependencies required)
- `run-tests.js` - Standalone Node.js test runner (no npm packages required)

## Running Tests

### Option 1: Browser-Based Tests (Recommended - No Installation Required)

Simply open the test HTML files in any modern web browser. The tests will run automatically and display results.

- `test-runner.html` - Tests for input validation (Properties 1 & 2)
- `test-confidence.html` - Tests for confidence calculation (Properties 6 & 8)

### Option 2: Node.js (if available)

```bash
node run-tests.js
```

### Option 3: Jest with fast-check (requires npm)

```bash
npm install
npm test
```

## Test Coverage

### Property 1: Valid numeric inputs are accepted and stored
**Validates: Requirements 1.3**

Tests that valid numeric inputs (where conversions ≤ visitors) are accepted by the validation function.
- Runs 100 iterations with random valid inputs
- Ensures all valid combinations are accepted

### Property 2: Invalid inputs are rejected
**Validates: Requirements 1.4, 1.5**

Tests that invalid inputs are properly rejected:
- Non-numeric inputs (strings like "abc", "not-a-number")
- Conversions exceeding visitors
- Negative numbers for visitors or conversions

Each sub-test runs 100 iterations with randomly generated invalid inputs.

### Property 4: Conversion rates are formatted correctly
**Validates: Requirements 3.1, 3.2**

Tests that conversion rates are displayed as percentages with exactly one decimal place.
- Runs 100 iterations with random valid inputs
- Verifies formatting is consistent

### Property 5: Conversion rate formula is correct
**Validates: Requirements 3.3**

Tests that conversion rates are calculated using the correct formula: (conversions / visitors) × 100.
- Runs 100 iterations with random valid inputs
- Verifies mathematical correctness

### Property 6: Confidence level is formatted correctly
**Validates: Requirements 4.1**

Tests that confidence levels are displayed as percentages with no decimal places (integers).
- Runs 100 iterations with random z-score values
- Verifies the result is an integer between 0 and 100

### Property 7: Z-score calculation is mathematically correct
**Validates: Requirements 4.2**

Tests that z-scores are calculated using the correct two-proportion z-test formula.
- Runs 100 iterations with random valid inputs
- Verifies mathematical correctness against the formula

### Property 8: Z-score to confidence conversion is correct
**Validates: Requirements 4.3**

Tests that z-scores are correctly converted to confidence percentages using the standard normal distribution CDF.
- Runs 100 iterations with random z-score values
- Verifies the conversion formula is correct
- Tests symmetry (positive and negative z-scores give same confidence)
- Tests monotonicity (higher z-scores give higher confidence)
- Tests known values (z=1.96 ≈ 95%, z=2.58 ≈ 99%)

### Legacy local verdict badge uses p-value
**Validates: Requirements 5.1, 5.2**

Tests that the standalone legacy badge is explicitly qualified and uses the
unrounded local p-value estimate.
- Runs 100 iterations with random p-values
- Verifies p < 0.05 shows "Legacy: statistically significant"
- Verifies p ≥ 0.05 shows "Legacy: not statistically significant"
- Verifies no rounded confidence value is used as the backend decision
- Verifies the UI identifies the backend API as authoritative

## Edge Cases Tested

1. **Empty inputs** - Should be accepted (user is typing)
2. **Zero values** - Should be valid
3. **Conversions equal to visitors** - Should be valid (100% conversion rate)

## Test Results

All tests should pass. If any test fails, it indicates a bug in the validation logic that needs to be fixed.

## Phase 12 quality commands

Frontend:

```bash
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
```

Backend:

```powershell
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

The test layers are:

- unit and property tests for legacy frontend calculations;
- Jest jsdom E2E-style tests for the static legacy flow;
- backend pytest unit/property/integration/API/report tests;
- repeatable ingestion/performance budgets using `tracemalloc` and `perf_counter`;
- source/DOM accessibility automation for labels, landmarks, live regions, focus, and contrast declarations.

Browser automation is limited to the repository-compatible jsdom static-flow tests. A manual
browser pass is still required for real screen-reader behavior, actual contrast, responsive
layout, and browser-specific keyboard behavior. Native PDF is out of scope; browser print-to-PDF
remains the supported workflow.

## Phase 13 security and container commands

```powershell
$env:PYTHONPATH = "backend\src"
python -m pytest backend\tests\test_security.py backend\tests\test_ingestion.py backend\tests\test_api.py -q
python -m pytest backend\tests -q
python -m ruff check backend\src backend\tests
python -m mypy backend\src
python -m pip_audit -r backend\constraints.txt --no-deps --disable-pip
npm run test:quality-gates
npm run lint
npm run typecheck
```

Container commands, when Docker is available:

```powershell
docker build --no-cache -t experimentlens:phase13 .
docker run --rm -d --name experimentlens-phase13 -p 8000:8000 experimentlens:phase13
Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8000/health
docker stop experimentlens-phase13
docker compose up --build
docker compose down
```

CI includes a maintained Gitleaks action for secret scanning and least-privilege
read-only workflow permissions. A local secret scan is not claimed unless
Gitleaks is installed and actually run.
