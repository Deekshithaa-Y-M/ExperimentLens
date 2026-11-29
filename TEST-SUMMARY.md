# Property-Based Test Implementation Summary

## Task: 2.1 Write property test for input validation

### Tests Implemented

#### Property 1: Valid numeric inputs are accepted and stored
**Validates: Requirements 1.3**

- Tests that any valid numeric input where conversions ≤ visitors is accepted
- Runs 100 iterations with randomly generated valid inputs
- Verifies that `validateInput()` returns `{valid: true, error: ''}`

#### Property 2: Invalid inputs are rejected
**Validates: Requirements 1.4, 1.5**

Three sub-tests covering different invalid input scenarios:

1. **Non-numeric inputs**: Tests strings like "abc", "not-a-number", "12.34.56"
   - Runs 100 iterations with random invalid strings
   - Verifies rejection with appropriate error message

2. **Conversions exceeding visitors**: Tests cases where conversions > visitors
   - Runs 100 iterations with random values where conversions > visitors
   - Verifies error message contains "Conversions cannot exceed visitors"

3. **Negative numbers**: Tests negative values for both visitors and conversions
   - Runs 100 iterations with random negative values
   - Verifies error message contains "non-negative"

### Edge Cases Covered

1. **Empty inputs**: Verifies that empty strings are accepted (user typing state)
2. **Zero values**: Verifies that 0 visitors and 0 conversions are valid
3. **Conversions equal to visitors**: Verifies 100% conversion rate is valid (100 iterations)

## Test Files Created

1. **calculator.properties.test.js** - Jest/fast-check implementation (requires npm)
2. **test-runner.html** - Browser-based test runner (no dependencies)
3. **run-tests.js** - Standalone Node.js test runner (no npm packages)
4. **TESTING.md** - Documentation for running tests

## How to Run Tests

### Recommended: Browser-Based (No Installation)
Open `test-runner.html` in any web browser. Tests run automatically.

### Alternative: Node.js
```bash
node run-tests.js
```

### With npm (if Node.js and npm are installed)
```bash
npm install
npm test
```

## Test Annotations

All tests are properly annotated according to the design document requirements:

- `// **Feature: ab-test-calculator, Property 1: Valid numeric inputs are accepted and stored**`
- `// **Feature: ab-test-calculator, Property 2: Invalid inputs are rejected**`

Each test explicitly references the correctness property it validates.

## Task: 6.1 Write property test for verdict badge logic

### Tests Implemented

#### Legacy local verdict badge uses p-value
**Validates: Requirements 5.1, 5.2**

- Tests that the legacy badge displays based on the unrounded local p-value
- Runs 100 iterations with randomly generated p-values
- Verifies p < 0.05: className='significant', text='Legacy: statistically significant'
- Verifies p ≥ 0.05: className='not-significant', text='Legacy: not statistically significant'
- Verifies the backend API is identified as authoritative

### Edge Cases Covered

1. **p = 0.05**: Verifies the local result is not significant
2. **p < 0.05**: Verifies the local result is statistically significant
3. **p = 1**: Verifies the local result is not significant
4. **Boundary behavior**: Verifies the p-value threshold is exclusive

### Test Annotations

Test is properly annotated according to the design document requirements:
- `// **Feature: ab-test-calculator, Property 9: Verdict badge reflects confidence threshold**`

The test explicitly references the correctness property it validates.

## Expected Results

All tests should pass:
- ✓ Property 1: Valid numeric inputs are accepted and stored
- ✓ Property 2: Invalid inputs are rejected - non-numeric inputs
- ✓ Property 2: Invalid inputs are rejected - conversions > visitors
- ✓ Property 2: Invalid inputs are rejected - negative numbers
- ✓ Edge Case: Empty inputs are accepted (typing state)
- ✓ Edge Case: Zero values are valid
- ✓ Edge Case: Conversions equal to visitors is valid

## Verification

The tests verify the `validateInput()` function from `calculator.js` correctly:
1. Accepts all valid numeric inputs where conversions ≤ visitors
2. Rejects non-numeric inputs
3. Rejects conversions > visitors
4. Rejects negative numbers
5. Handles edge cases appropriately

This provides comprehensive property-based testing coverage for input validation as specified in the requirements.
