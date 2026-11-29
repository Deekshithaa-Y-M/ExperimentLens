import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { JSDOM } from "jsdom";

const root = process.cwd();
const mode = process.argv[2];

function checkSyntax(file) {
  const result = spawnSync(process.execPath, ["--check", file], {
    cwd: root,
    encoding: "utf8",
  });
  if (result.status !== 0) {
    process.stderr.write(result.stderr || result.stdout);
    process.exit(result.status || 1);
  }
}

if (mode === "lint" || mode === "typecheck") {
  throw new Error(`${mode} must be run through the package script`);
} else if (mode === "build") {
  fs.mkdirSync(path.join(root, "dist"), { recursive: true });
  for (const file of ["index.html", "experimentlens.css", "experimentlens.js"]) {
    fs.copyFileSync(path.join(root, file), path.join(root, "dist", file));
  }
  fs.mkdirSync(path.join(root, "dist", "legacy"), { recursive: true });
  for (const file of ["index.html", "styles.css", "calculator.js"]) {
    const source = file === "index.html"
      ? path.join(root, "legacy", file)
      : path.join(root, file);
    const destination = file === "index.html"
      ? path.join(root, "dist", "legacy", file)
      : path.join(root, "dist", file);
    fs.copyFileSync(source, destination);
  }
  console.log("PASS: static ExperimentLens dashboard build -> dist/");
} else if (mode === "validate-static") {
  const html = fs.readFileSync(path.join(root, "index.html"), "utf8");
  const required = [
    'id="analysis-form"',
    'id="api-base"',
    'id="analysis-mode"',
    'id="mde-value"',
    'id="results-section"',
    'id="download-json"',
    'id="download-html"',
    'href="legacy/index.html"',
  ];
  for (const marker of required) {
    if (!html.includes(marker)) throw new Error(`missing static marker: ${marker}`);
  }
  if (html.includes('src="calculator.js"')) {
    throw new Error("the main dashboard must not load the legacy calculator");
  }
  checkSyntax(path.join(root, "experimentlens.js"));
  checkSyntax(path.join(root, "calculator.js"));
  for (const asset of ["experimentlens.css", "experimentlens.js", "legacy/index.html"]) {
    if (!fs.existsSync(path.join(root, asset))) throw new Error(`missing dashboard asset: ${asset}`);
  }
  console.log("PASS: static HTML/JavaScript validation");
} else if (mode === "performance") {
  const dom = new JSDOM(
    fs.readFileSync(path.join(root, "legacy", "index.html"), "utf8"),
    { runScripts: "dangerously", url: "https://example.invalid/legacy/" },
  );
  dom.window.eval(fs.readFileSync(path.join(root, "calculator.js"), "utf8"));
  const calculateZScore = dom.window.calculateZScore;
  const start = process.hrtime.bigint();
  let peak = 0;
  for (let i = 0; i < 10000; i += 1) {
    const z = calculateZScore(1000 + i, 100 + (i % 100), 1000 + i, 150 + (i % 100));
    if (!Number.isFinite(z)) throw new Error("non-finite frontend z-score");
    peak = Math.max(peak, Math.abs(z));
  }
  const elapsedMs = Number(process.hrtime.bigint() - start) / 1e6;
  if (elapsedMs >= 500) throw new Error(`frontend performance budget exceeded: ${elapsedMs.toFixed(2)} ms`);
  console.log(`PASS: 10,000 frontend calculations in ${elapsedMs.toFixed(2)} ms (peak |z| ${peak.toFixed(3)})`);
} else if (mode === "validate-quality-gates") {
  const lintFixture = path.join(root, ".quality-lint-fixture.js");
  const typeFixture = path.join(root, ".quality-type-fixture.js");
  try {
    fs.writeFileSync(lintFixture, "const unusedName = 1;\nconsole.log(missingName);\n");
    const lintResult = spawnSync(
      process.execPath,
      [path.join(root, "node_modules", "eslint", "bin", "eslint.js"), lintFixture],
      { cwd: root, encoding: "utf8" },
    );
    if (lintResult.status === 0) {
      throw new Error("lint gate did not reject representative unused/undefined names");
    }

    fs.writeFileSync(typeFixture, "/** @type {number} */\nconst value = \"not a number\";\nconsole.log(value);\n");
    const typeResult = spawnSync(
      process.execPath,
      [path.join(root, "node_modules", "typescript", "bin", "tsc"), "--allowJs", "--checkJs", "--noEmit", "--target", "ES2022", "--module", "NodeNext", "--moduleResolution", "NodeNext", typeFixture],
      { cwd: root, encoding: "utf8" },
    );
    if (typeResult.status === 0) {
      throw new Error("type gate did not reject a representative number/string mismatch");
    }
    console.log("PASS: lint gate rejects undefined/unused code; type gate rejects JSDoc type mismatch");
  } finally {
    fs.rmSync(lintFixture, { force: true });
    fs.rmSync(typeFixture, { force: true });
  }
} else {
  throw new Error("usage: node frontend-quality.js <build|validate-static|performance|validate-quality-gates>");
}
