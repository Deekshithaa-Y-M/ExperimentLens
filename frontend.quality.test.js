/**
 * @jest-environment jsdom
 */

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { jest } from "@jest/globals";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const dashboardHtml = fs.readFileSync(path.join(__dirname, "index.html"), "utf8");
const legacyHtml = fs.readFileSync(path.join(__dirname, "legacy", "index.html"), "utf8");
const css = fs.readFileSync(path.join(__dirname, "styles.css"), "utf8");
const legacyScript = fs.readFileSync(path.join(__dirname, "calculator.js"), "utf8");
const dashboardScript = fs.readFileSync(path.join(__dirname, "experimentlens.js"), "utf8");

function setupDOM(html, script) {
  const parsed = new DOMParser().parseFromString(html, "text/html");
  document.documentElement.innerHTML = parsed.documentElement.innerHTML;
  const runner = document.createElement("script");
  runner.textContent = script;
  document.body.appendChild(runner);
  if (script === legacyScript) {
    document.dispatchEvent(new Event("DOMContentLoaded", { bubbles: true }));
  }
}

describe("Legacy calculator E2E", () => {
  beforeEach(() => setupDOM(legacyHtml, legacyScript));
  afterEach(() => {
    document.body.innerHTML = "";
    document.head.innerHTML = "";
  });

  test("E2E legacy: valid input yields visible legacy-labelled result and reset", () => {
    document.getElementById("control-visitors").value = "1000";
    document.getElementById("control-conversions").value = "100";
    document.getElementById("variant-visitors").value = "1000";
    document.getElementById("variant-conversions").value = "200";
    document.getElementById("calculate-btn").click();

    expect(document.getElementById("results-section").classList.contains("hidden")).toBe(false);
    expect(document.getElementById("verdict-badge").textContent).toContain("Legacy:");
    expect(document.querySelector(".legacy-notice").textContent).toContain("authoritative");

    document.getElementById("control-visitors").dispatchEvent(new Event("input", { bubbles: true }));
    expect(document.getElementById("results-section").classList.contains("hidden")).toBe(true);
  });

  test("E2E legacy: invalid conversion count identifies the fields and error", () => {
    const controlVisitors = document.getElementById("control-visitors");
    const controlConversions = document.getElementById("control-conversions");
    controlVisitors.value = "100";
    controlConversions.value = "150";
    document.getElementById("variant-visitors").value = "100";
    document.getElementById("variant-conversions").value = "50";
    document.getElementById("calculate-btn").click();
    expect(document.querySelector(".error-message")).toBeTruthy();
    expect(document.querySelector(".error-message").textContent).toContain("Control Group Error");
    expect(document.querySelector(".error-message").textContent).toContain("Conversions cannot exceed visitors");
  });
});

describe("ExperimentLens dashboard E2E", () => {
  beforeEach(() => {
    window.fetch = jest.fn();
    setupDOM(dashboardHtml, dashboardScript);
  });
  afterEach(() => {
    document.body.innerHTML = "";
    document.head.innerHTML = "";
    jest.restoreAllMocks();
  });

  function analysisResponse(status = "confirmatory") {
    return {
      experiment_id: "demo",
      analysis: {
        analysis_status: status,
        control_counts: { success_count: 100, eligible_count: 1000 },
        treatment_counts: { success_count: 150, eligible_count: 1000 },
        control_rate: 0.1,
        treatment_rate: 0.15,
        absolute_lift: 0.05,
        relative_lift: 0.5,
        control_interval: { lower: 0.08, upper: 0.12 },
        treatment_interval: { lower: 0.12, upper: 0.18 },
        difference_interval: { lower: 0.016, upper: 0.084 },
        p_value: 0.0007,
        absolute_mde: 0.02,
        alpha: 0.05,
        confidence_level: 0.95,
        metric_direction: "higher",
        mde_direction: "either",
        selected_method: "two_proportion_z",
        planned_power: 0.8,
        required_control_sample_size: 3841,
        required_treatment_sample_size: 3841,
        reliability: "review_recommended",
        reliability_audit: {
          overall_reliability: "review_recommended",
          findings: [{
            code: "underpowered",
            severity: "warning",
            message: "The experiment is underpowered.",
            evidence: "1000 users per arm",
            remediation: "Collect the planned sample.",
            blocking: false,
          }],
        },
        warnings: [],
        explanation: {
          why_this_conclusion: "The observed effect is uncertain.",
          difference: "The estimate is +5 percentage points.",
          uncertainty: "The confidence interval is wide.",
          statistical_significance: "The p-value is below alpha.",
          practical_significance: "The estimate exceeds the practical threshold.",
          next_steps: ["Collect more users."],
        },
      },
    };
  }

  async function submit() {
    document.getElementById("analysis-form").dispatchEvent(
      new Event("submit", { bubbles: true, cancelable: true }),
    );
    await new Promise((resolve) => setTimeout(resolve, 0));
  }

  test("E2E: submits the API contract and renders status, estimates, findings, and explanation", async () => {
    window.fetch.mockResolvedValue({
      ok: true,
      json: async () => analysisResponse(),
    });
    await submit();
    expect(window.fetch).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/api/v1/analyses",
      expect.objectContaining({ method: "POST" }),
    );
    const request = JSON.parse(window.fetch.mock.calls[0][1].body);
    expect(request.control).toMatchObject({
      assignment_count: 1000,
      records_received: 1000,
      eligible_count: 1000,
      success_count: 100,
    });
    expect(request.config).toMatchObject({
      mode: "confirmatory",
      mde_value: 0.02,
      confidence_level: 0.95,
      expected_treatment_share: 0.5,
      metric_direction: "higher",
      mde_direction: "either",
      pre_registered: true,
      primary_metric_prespecified: true,
      registered_before_outcome_inspection: true,
      hypothesis_count: 1,
      primary_hypothesis_count: 1,
      interim_looks: 0,
      cross_group_count: 0,
    });
    expect(document.getElementById("status-title").textContent).toBe("Confirmatory analysis");
    expect(document.getElementById("absolute-lift").textContent).toContain("5");
    expect(document.getElementById("lift-interval").textContent).toContain("1.6");
    expect(document.getElementById("control-interval").textContent).toContain("95%");
    expect(document.getElementById("finding-list").textContent).toContain("Collect the planned sample.");
    expect(document.getElementById("explanation-summary").textContent).toContain("uncertain");
  });

  test("E2E: renders verdict, design status, SRM p-value, and syncs pre-registration notice", async () => {
    const resp = analysisResponse("confirmatory");
    resp.analysis.verdict = "statistically_significant_practical_impact_uncertain";
    resp.analysis.evidence_status = "significant";
    resp.analysis.design_status = "underpowered";
    resp.analysis.srm_p_value = 0.4821;
    resp.analysis.observed_treatment_share = 0.503;
    window.fetch.mockResolvedValue({ ok: true, json: async () => resp });
    await submit();

    expect(document.getElementById("verdict-result").textContent).toContain("statistically_significant_practical_impact_uncertain");
    expect(document.getElementById("verdict-banner").hidden).toBe(false);
    expect(document.getElementById("design-status-result").textContent).toBe("Underpowered");
    expect(document.getElementById("srm-p-value-result").textContent).toContain("0.4821");

    const mode = document.getElementById("analysis-mode");
    const prereg = document.getElementById("pre-registered");
    const notice = document.getElementById("prereg-notice");
    prereg.checked = false;
    prereg.dispatchEvent(new Event("change", { bubbles: true }));
    expect(notice.hidden).toBe(false);
    document.getElementById("switch-exploratory-button").click();
    expect(mode.value).toBe("exploratory");
    expect(notice.hidden).toBe(true);
  });

  test.each(["blocked", "exploratory"])("E2E: preserves %s result state", async (status) => {
    window.fetch.mockResolvedValue({
      ok: true,
      json: async () => analysisResponse(status),
    });
    await submit();
    expect(document.getElementById("status-pill").textContent).toBe(status);
    expect(document.getElementById("status-title").textContent.toLowerCase()).toContain(
      status === "blocked" ? "blocked" : "exploratory",
    );
  });

  test("E2E: gives a useful message when the API cannot be reached", async () => {
    window.fetch.mockRejectedValue(new TypeError("fetch failed"));
    await submit();
    expect(document.getElementById("form-error").textContent).toContain("Could not reach the API");
    expect(document.getElementById("results-section").hidden).toBe(true);
  });

  test("E2E: surfaces structured API validation details", async () => {
    window.fetch.mockResolvedValue({
      ok: false,
      status: 422,
      json: async () => ({
        error: {
          code: "invalid_analysis_request",
          message: "Request validation failed",
          details: [{ location: ["control", "success_count"], message: "must be non-negative" }],
        },
      }),
    });
    await submit();
    expect(document.getElementById("form-error").textContent).toContain("control.success_count");
  });

  test("E2E: requests a JSON report for the exact submitted analysis", async () => {
    window.fetch.mockResolvedValueOnce({
      ok: true,
      json: async () => analysisResponse(),
    }).mockResolvedValueOnce({
      ok: true,
      blob: async () => new Blob(["{}"]),
      headers: { get: () => 'attachment; filename="experimentlens-report-demo.json"' },
    });
    Object.defineProperty(URL, "createObjectURL", { configurable: true, value: jest.fn(() => "blob:test") });
    Object.defineProperty(URL, "revokeObjectURL", { configurable: true, value: jest.fn() });
    jest.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    await submit();
    document.getElementById("control-success").value = "999";
    document.getElementById("download-json").click();
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(window.fetch.mock.calls[1][0]).toBe("http://127.0.0.1:8000/api/v1/reports/json");
    expect(JSON.parse(window.fetch.mock.calls[1][1].body).control.success_count).toBe(100);
    expect(document.getElementById("report-status").textContent).toContain("JSON report downloaded");
  });
});

describe("Frontend accessibility automation", () => {
  beforeEach(() => setupDOM(dashboardHtml, dashboardScript));

  test("Accessibility: dashboard has labels, landmarks, live results, and focus styling", () => {
    expect(document.querySelector("header.site-header")).not.toBeNull();
    expect(document.querySelector("main#main-content")).not.toBeNull();
    expect(document.querySelectorAll("label").length).toBeGreaterThanOrEqual(20);
    for (const input of document.querySelectorAll("input")) {
      expect(document.querySelector(`label[for="${input.id}"]`)).not.toBeNull();
    }
    expect(document.getElementById("results-section").getAttribute("aria-live")).toBe("polite");
    expect(document.getElementById("form-error").getAttribute("role")).toBe("alert");
    expect(document.getElementById("analysis-status").getAttribute("role")).toBe("status");
    expect(fs.readFileSync(path.join(__dirname, "experimentlens.css"), "utf8")).toMatch(
      /:focus-visible[^}]*outline:/,
    );
  });

  test("Accessibility: primary keyboard path starts with skip link then form controls", () => {
    const firstFocusable = document.querySelector("a.skip-link");
    expect(firstFocusable.textContent).toContain("Skip to analysis form");
    expect(document.querySelector("label[for='experiment-id']")).not.toBeNull();
    expect(document.getElementById("analyze-button").type).toBe("submit");
  });
});

describe("Legacy accessibility automation", () => {
  beforeEach(() => setupDOM(legacyHtml, legacyScript));
  test("legacy tool remains clearly labelled and has labelled inputs", () => {
    expect(document.querySelector("h1").textContent).toContain("Legacy");
    expect(document.querySelectorAll("label").length).toBe(4);
    expect(document.querySelector("a[href='../index.html']").textContent).toContain("ExperimentLens dashboard");
    expect(css).toMatch(/:focus/);
  });
});
