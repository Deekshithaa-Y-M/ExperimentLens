import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';

const directory = path.dirname(fileURLToPath(import.meta.url));
const calculatorSource = fs.readFileSync(path.join(directory, 'calculator.js'), 'utf8');
const pageSource = fs.readFileSync(path.join(directory, 'legacy', 'index.html'), 'utf8');

describe('Legacy frontend interpretation boundary', () => {
  test('does not present a backend winner claim or rounded-confidence decision', () => {
    expect(calculatorSource).not.toContain('Significant Winner!');
    expect(calculatorSource).not.toContain('confidence > 95');
    expect(calculatorSource).toContain('isSignificant: pValue < 0.05');
    expect(pageSource).toContain('Legacy standalone calculator');
    expect(pageSource).toContain('not the authoritative ExperimentLens analysis');
  });

  test('clears every explanation field when results are cleared or errors occur', () => {
    expect(calculatorSource).toContain("explanation-summary");
    expect(calculatorSource).toContain("explanation-difference");
    expect(calculatorSource).toContain("explanation-uncertainty");
    expect(calculatorSource).toContain("explanation-significance");
    expect(calculatorSource).toContain("explanation-practical");
    expect(calculatorSource).toContain("explanation-next-steps");
    expect(calculatorSource).toMatch(/explanationWarnings\.textContent = (['"]{2})/);
    expect(calculatorSource).toContain("clearResults();");
  });
});
