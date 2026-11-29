(() => {
  const formElement = document.getElementById("analysis-form");

  if (!(formElement instanceof HTMLFormElement)) {
    return;
  }
  const form = formElement;

  function getInput(id) {
    const element = document.getElementById(id);
    if (!(element instanceof HTMLInputElement)) {
      throw new Error(`Missing input field: ${id}`);
    }
    return element;
  }

  function getButton(id) {
    const element = document.getElementById(id);
    if (!(element instanceof HTMLButtonElement)) {
      throw new Error(`Missing button: ${id}`);
    }
    return element;
  }

  function getSelect(id) {
    const element = document.getElementById(id);
    if (!(element instanceof HTMLSelectElement)) {
      throw new Error(`Missing select field: ${id}`);
    }
    return element;
  }

  const apiBaseInput = getInput("api-base");
  const analyzeButton = getButton("analyze-button");
  const emptyState = document.getElementById("empty-state");
  const resultsSection = document.getElementById("results-section");
  const formError = document.getElementById("form-error");
  const reportStatus = document.getElementById("report-status");
  let latestAnalysis = null;

  const isLocalPreview = ["localhost", "127.0.0.1"].includes(window.location.hostname);
  apiBaseInput.value = document.documentElement.dataset.apiBase
    || (isLocalPreview ? "http://127.0.0.1:8000" : "");
  if (!apiBaseInput.value) {
    apiBaseInput.placeholder = "Not configured — enter the deployed HTTPS API address";
  }

  const numberFormat = new Intl.NumberFormat(undefined, { maximumSignificantDigits: 5 });
  const percentageFormat = new Intl.NumberFormat(undefined, {
    style: "percent",
    maximumFractionDigits: 3,
  });

  function numberValue(id, label) {
    const input = getInput(id);
    const value = Number(input.value);
    if (input.value.trim() === "" || !Number.isSafeInteger(value) || value < 0) {
      input.setAttribute("aria-invalid", "true");
      throw new Error(`${label} must be a whole number greater than or equal to zero.`);
    }
    input.removeAttribute("aria-invalid");
    return value;
  }

  function proportionValue(id, label, maximum) {
    const input = getInput(id);
    const value = Number(input.value);
    if (input.value.trim() === "" || !Number.isFinite(value) || value <= 0 || value >= maximum) {
      input.setAttribute("aria-invalid", "true");
      throw new Error(`${label} must be greater than zero and less than ${maximum}.`);
    }
    input.removeAttribute("aria-invalid");
    return value;
  }

  function armPayload(prefix) {
    const arm = {
      assignment_count: numberValue(`${prefix}-assignment`, `${prefix} assigned users`),
      records_received: numberValue(`${prefix}-records`, `${prefix} records received`),
      eligible_count: numberValue(`${prefix}-eligible`, `${prefix} eligible users`),
      success_count: numberValue(`${prefix}-success`, `${prefix} conversions`),
      excluded_count: numberValue(`${prefix}-excluded`, `${prefix} excluded records`),
      missing_count: numberValue(`${prefix}-missing`, `${prefix} missing outcomes`),
      invalid_count: numberValue(`${prefix}-invalid`, `${prefix} invalid records`),
      duplicate_count: numberValue(`${prefix}-duplicates`, `${prefix} duplicate users`),
    };
    if (arm.success_count > arm.eligible_count) {
      throw new Error(`${prefix} conversions cannot exceed eligible users.`);
    }
    return arm;
  }

  function apiBase() {
    let parsed;
    try {
      parsed = new URL(apiBaseInput.value.trim());
    } catch {
      throw new Error("Enter a valid API address, such as http://127.0.0.1:8000.");
    }
    if (!["http:", "https:"].includes(parsed.protocol) || parsed.username || parsed.password) {
      throw new Error("The API address must use HTTP or HTTPS and must not contain credentials.");
    }
    if (parsed.search || parsed.hash) {
      throw new Error("The API address must not contain a query string or fragment.");
    }
    return parsed.href.replace(/\/+$/, "");
  }

  function makeRequest() {
    const experimentId = getInput("experiment-id").value.trim();
    if (!experimentId) {
      throw new Error("Enter an experiment name or ID.");
    }
    const mdeValue = proportionValue("mde-value", "Practical threshold", 1);
    const alpha = proportionValue("alpha-value", "Significance threshold", 1);
    const confidenceLevel = proportionValue("confidence-level", "Confidence interval level", 1);
    const targetPower = proportionValue("target-power", "Target power", 1);
    const expectedTreatmentShare = proportionValue(
      "expected-treatment-share",
      "Planned treatment allocation",
      1,
    );
    if (targetPower >= 1) {
      throw new Error("Target power must be less than 1.");
    }
    return {
      experiment_id: experimentId,
      control: armPayload("control"),
      treatment: armPayload("treatment"),
      config: {
        mode: getSelect("analysis-mode").value,
        mde_type: "absolute",
        mde_value: mdeValue,
        alpha,
        confidence_level: confidenceLevel,
        target_power: targetPower,
        expected_treatment_share: expectedTreatmentShare,
        metric_direction: getSelect("metric-direction").value,
        mde_direction: getSelect("mde-direction").value,
        pre_registered: getInput("pre-registered").checked,
        primary_metric_prespecified: getInput("primary-metric-prespecified").checked,
        registered_before_outcome_inspection: getInput("registered-before-outcome").checked,
        multiplicity_adjustment_applied: getInput("multiplicity-adjustment").checked,
        multiplicity_adjustment_method: getInput("adjustment-method").value.trim() || null,
        hypothesis_count: numberValue("hypothesis-count", "Hypotheses evaluated"),
        primary_hypothesis_count: numberValue("primary-hypothesis-count", "Primary hypotheses"),
        interim_looks: numberValue("interim-looks", "Interim outcome reviews"),
        cross_group_count: numberValue("cross-group-count", "Users observed in both groups"),
        registered_stopping_rule: getSelect("stopping-rule").value,
        analysis_before_end_condition: getInput("analysis-before-end").checked,
        optional_stopping_declared: getInput("optional-stopping").checked,
      },
    };
  }

  function setText(id, value) {
    document.getElementById(id).textContent = value;
  }

  function formatRate(value) {
    return value === null || value === undefined ? "Not available" : percentageFormat.format(value);
  }

  function formatCount(value) {
    return value === null || value === undefined ? "Not available" : numberFormat.format(value);
  }

  function formatInterval(interval) {
    if (!interval || interval.lower === null || interval.upper === null) {
      return "Interval not available";
    }
    return `${formatRate(interval.lower)} to ${formatRate(interval.upper)}`;
  }

  function statusDescription(analysis) {
    if (analysis.analysis_status === "blocked") {
      return ["Analysis blocked", "Data or design checks prevent a confirmatory conclusion."];
    }
    if (analysis.analysis_status === "exploratory") {
      return ["Exploratory analysis", "Use this result to generate hypotheses, not as a confirmatory verdict."];
    }
    return ["Confirmatory analysis", "Interpret the estimate together with uncertainty, reliability, and the experiment plan."];
  }

  function addFinding(list, finding) {
    const item = document.createElement("li");
    item.className = `finding-card severity-${finding.severity || "info"}`;
    const heading = document.createElement("div");
    heading.className = "finding-heading";
    const title = document.createElement("strong");
    title.textContent = finding.message || finding.code || "Reliability finding";
    heading.append(title);
    const badge = document.createElement("span");
    badge.className = "finding-badge";
    badge.textContent = finding.blocking ? "Blocking" : (finding.severity || "info");
    heading.append(badge);
    item.append(heading);
    if (finding.evidence) {
      const evidence = document.createElement("p");
      evidence.textContent = `Evidence: ${finding.evidence}`;
      item.append(evidence);
    }
    if (finding.remediation) {
      const action = document.createElement("p");
      action.textContent = `Next step: ${finding.remediation}`;
      item.append(action);
    }
    list.append(item);
  }

  function renderResults(response, request, base) {
    const analysis = response.analysis;
    if (!analysis) {
      throw new Error("The API response did not contain an analysis result.");
    }
    emptyState.hidden = true;
    resultsSection.hidden = false;
    const [title, detail] = statusDescription(analysis);
    setText("status-title", title);
    setText("status-detail", detail);
    const statusPill = document.getElementById("status-pill");
    statusPill.textContent = analysis.analysis_status || "Unknown";
    statusPill.className = `status-pill status-${analysis.analysis_status || "unknown"}`;

    const controlCount = analysis.control_counts;
    const treatmentCount = analysis.treatment_counts;
    setText("control-rate", formatRate(analysis.control_rate));
    setText("treatment-rate", formatRate(analysis.treatment_rate));
    setText("control-counts", controlCount ? `${formatCount(controlCount.success_count)} / ${formatCount(controlCount.eligible_count)} eligible` : "");
    setText("treatment-counts", treatmentCount ? `${formatCount(treatmentCount.success_count)} / ${formatCount(treatmentCount.eligible_count)} eligible` : "");
    const confidenceLabel = `${formatRate(analysis.confidence_level)} CI`;
    setText("control-interval", `${confidenceLabel}: ${formatInterval(analysis.control_interval)}`);
    setText("treatment-interval", `${confidenceLabel}: ${formatInterval(analysis.treatment_interval)}`);
    setText("absolute-lift", formatRate(analysis.absolute_lift));
    setText(
      "lift-interval",
      `${formatRate(analysis.confidence_level)} interval: ${formatInterval(analysis.difference_interval)}`,
    );
    setText("relative-lift", formatRate(analysis.relative_lift));
    setText("p-value", analysis.p_value === null || analysis.p_value === undefined ? "Not available" : numberFormat.format(analysis.p_value));
    setText("mde-value-result", formatRate(analysis.absolute_mde ?? analysis.mde_value));
    setText("alpha-result", formatRate(analysis.alpha));
    setText("selected-method", analysis.selected_method || "Not available");
    setText("metric-direction-result", analysis.metric_direction || "Not available");
    setText("mde-direction-result", analysis.mde_direction || "Not available");
    setText("planned-power", formatRate(analysis.planned_power));
    const plannedSample = analysis.required_control_sample_size && analysis.required_treatment_sample_size
      ? `${formatCount(analysis.required_control_sample_size)} control / ${formatCount(analysis.required_treatment_sample_size)} treatment`
      : "Not available";
    setText("planned-sample", plannedSample);

    const audit = analysis.reliability_audit;
    const reliability = audit?.overall_reliability || analysis.reliability || "Not available";
    setText("reliability-label", reliability.replaceAll("_", " "));
    setText("reliability-summary", audit?.summary || `Reliability status: ${reliability.replaceAll("_", " ")}.`);
    const findings = document.getElementById("finding-list");
    findings.replaceChildren();
    const reported = new Set();
    for (const finding of [...(audit?.findings || []), ...(analysis.warnings || [])]) {
      if (!reported.has(finding.code)) {
        addFinding(findings, finding);
        reported.add(finding.code);
      }
    }
    if (findings.childElementCount === 0) {
      const item = document.createElement("li");
      item.className = "no-findings";
      item.textContent = "No reliability findings were returned for this analysis.";
      findings.append(item);
    }

    const explanation = analysis.explanation || {};
    setText("explanation-summary", explanation.why_this_conclusion || explanation.what_happened || "The API did not provide a plain-language summary.");
    setText("explanation-difference", explanation.difference || "Not available");
    setText("explanation-uncertainty", explanation.uncertainty || "Not available");
    setText("explanation-significance", explanation.statistical_significance || "Not available");
    setText("explanation-practical", explanation.practical_significance || "Not available");
    const nextSteps = document.getElementById("next-steps");
    nextSteps.replaceChildren();
    for (const step of explanation.next_steps || []) {
      const item = document.createElement("li");
      item.textContent = step;
      nextSteps.append(item);
    }
    if (nextSteps.childElementCount === 0) {
      const item = document.createElement("li");
      item.textContent = "Review the estimates and reliability findings before making a decision.";
      nextSteps.append(item);
    }
    latestAnalysis = { request, base };
    getButton("download-json").disabled = false;
    getButton("download-html").disabled = false;
  }

  async function responseError(response) {
    let payload;
    try {
      payload = await response.json();
    } catch {
      return `The API returned HTTP ${response.status} without a readable error message.`;
    }
    const error = payload.error;
    if (!error) {
      return `The API returned HTTP ${response.status}.`;
    }
    const details = Array.isArray(error.details)
      ? error.details.map((item) => `${(item.location || []).join(".")}: ${item.message}`).join("; ")
      : "";
    return details ? `${error.message || error.code}: ${details}` : (error.message || error.code || `HTTP ${response.status}`);
  }

  function showFormError(message) {
    formError.textContent = message;
    formError.hidden = false;
    formError.focus();
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    formError.hidden = true;
    reportStatus.hidden = true;
    try {
      apiBase();
    } catch (error) {
      showFormError(error instanceof Error ? error.message : "Enter a valid API address.");
      return;
    }
    if (!form.reportValidity()) {
      return;
    }
    try {
      const request = makeRequest();
      const base = apiBase();
      analyzeButton.disabled = true;
      analyzeButton.querySelector("span").textContent = "Analyzing…";
      resultsSection.setAttribute("aria-busy", "true");
      const response = await fetch(`${base}/api/v1/analyses`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(request),
      });
      if (!response.ok) {
        throw new Error(await responseError(response));
      }
      const body = await response.json();
      renderResults(body, request, base);
    } catch (error) {
      showFormError(error instanceof TypeError
        ? "Could not reach the API. Check that it is running, that the API address is correct, and that CORS allows this dashboard origin."
        : (error instanceof Error ? error.message : "The analysis request failed unexpectedly."));
    } finally {
      analyzeButton.disabled = false;
      analyzeButton.querySelector("span").textContent = "Run ExperimentLens analysis";
      resultsSection.setAttribute("aria-busy", "false");
    }
  });

  async function downloadReport(format) {
    if (!latestAnalysis) {
      return;
    }
    reportStatus.hidden = true;
    const button = getButton(`download-${format}`);
    button.disabled = true;
    try {
      const response = await fetch(`${latestAnalysis.base}/api/v1/reports/${format}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(latestAnalysis.request),
      });
      if (!response.ok) {
        throw new Error(await responseError(response));
      }
      const blob = await response.blob();
      const disposition = response.headers.get("Content-Disposition") || "";
      const nameMatch = disposition.match(/filename="?([^";]+)"?/i);
      const filename = (nameMatch ? nameMatch[1] : `experimentlens-report.${format}`).replace(/[\\/:*?"<>|]/g, "-");
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      link.hidden = true;
      document.body.append(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      reportStatus.textContent = `${format.toUpperCase()} report downloaded.`;
      reportStatus.className = "message success-message";
      reportStatus.hidden = false;
    } catch (error) {
      reportStatus.textContent = error instanceof TypeError
        ? "Could not reach the API to create the report. Check the API address and CORS configuration."
        : (error instanceof Error ? error.message : "The report could not be downloaded.");
      reportStatus.className = "message error-message";
      reportStatus.hidden = false;
    } finally {
      button.disabled = false;
    }
  }

  getButton("download-json").addEventListener("click", () => downloadReport("json"));
  getButton("download-html").addEventListener("click", () => downloadReport("html"));
})();
