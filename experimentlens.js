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
    const baselineRaw = getInput("planned-baseline-rate").value.trim();
    const plannedBaselineRate = baselineRaw === ""
      ? null
      : proportionValue("planned-baseline-rate", "Planned baseline rate", 1);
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
        planned_baseline_rate: plannedBaselineRate,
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
        track_peeks_from_history: getInput("track-peeks-history").checked,
      },
    };
  }

  function apiHeaders(includeJson = true) {
    /** @type {Record<string, string>} */
    const headers = {};
    if (includeJson) {
      headers["Content-Type"] = "application/json";
    }
    const keyInput = document.getElementById("api-key");
    if (keyInput instanceof HTMLInputElement && keyInput.value.trim()) {
      headers["X-API-Key"] = keyInput.value.trim();
    }
    return headers;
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

  function humanizeToken(value, fallback = "Not available") {
    if (!value) {
      return fallback;
    }
    return String(value).replaceAll("_", " ").replace(/^\w/, (ch) => ch.toUpperCase());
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
    const verdictLabel = analysis.verdict
      ? humanizeToken(analysis.verdict)
      : (analysis.analysis_status === "exploratory" ? "Not issued (exploratory)" : "Not available");
    const verdictBanner = document.getElementById("verdict-banner");
    setText("verdict-banner-label", verdictLabel);
    verdictBanner.hidden = false;
    const peekBanner = document.getElementById("peek-banner");
    if (typeof response.prior_looks === "number" && response.prior_looks > 0) {
      peekBanner.textContent = `Anti-peeking notice: "${response.experiment_id}" was already analyzed ${response.prior_looks} time(s) before (this is look #${response.look_number || response.prior_looks + 1}).`;
      peekBanner.hidden = false;
    } else {
      peekBanner.hidden = true;
    }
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
    setText("verdict-result", analysis.verdict ? `${verdictLabel} (${analysis.verdict})` : verdictLabel);
    setText("evidence-status-result", humanizeToken(analysis.evidence_status));
    setText("p-value", analysis.p_value === null || analysis.p_value === undefined ? "Not available" : numberFormat.format(analysis.p_value));
    const srmText = analysis.srm_p_value === null || analysis.srm_p_value === undefined
      ? "Not available"
      : `${numberFormat.format(analysis.srm_p_value)}${analysis.observed_treatment_share !== null && analysis.observed_treatment_share !== undefined ? ` (observed split ${formatRate(analysis.observed_treatment_share)})` : ""}`;
    setText("srm-p-value-result", srmText);
    setText("design-status-result", humanizeToken(analysis.design_status));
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
    latestAnalysis = { request, base, runId: response.run_id || null };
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
        headers: apiHeaders(true),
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
      const response = latestAnalysis.runId
        ? await fetch(`${latestAnalysis.base}/api/v1/reports/${latestAnalysis.runId}/${format}`, {
          method: "GET",
          headers: apiHeaders(false),
        })
        : await fetch(`${latestAnalysis.base}/api/v1/reports/${format}`, {
          method: "POST",
          headers: apiHeaders(true),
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

  function setCsvStatus(message, kind) {
    const csvStatus = document.getElementById("csv-status");
    csvStatus.textContent = message;
    csvStatus.className = `message ${kind === "error" ? "error-message" : "success-message"}`;
    csvStatus.hidden = false;
  }

  function applyArmCounts(prefix, arm) {
    getInput(`${prefix}-assignment`).value = String(arm.assignment_count);
    getInput(`${prefix}-records`).value = String(arm.records_received);
    getInput(`${prefix}-eligible`).value = String(arm.eligible_count);
    getInput(`${prefix}-success`).value = String(arm.success_count);
    getInput(`${prefix}-excluded`).value = String(arm.excluded_count);
    getInput(`${prefix}-missing`).value = String(arm.missing_count);
    getInput(`${prefix}-invalid`).value = String(arm.invalid_count);
    getInput(`${prefix}-duplicates`).value = String(arm.duplicate_count);
  }

  function renderCsvSummary(body) {
    const summaryBox = document.getElementById("csv-summary");
    const summaryText = document.getElementById("csv-summary-text");
    const issuesList = document.getElementById("csv-issues");
    const summary = body.summary || {};
    const windowNote = body.window_auto_detected ? "auto-detected window" : "custom window";
    summaryText.textContent = `Read ${summary.total_raw_rows ?? 0} rows (${summary.rows_retained ?? 0} retained, ${summary.rows_excluded ?? 0} excluded, ${body.cross_group_count ?? 0} cross-group users; ${windowNote}).`;
    issuesList.replaceChildren();
    for (const issue of body.issues || []) {
      const item = document.createElement("li");
      item.className = `issue-${issue.severity || "info"}`;
      item.textContent = `[${issue.severity}] ${issue.message}${issue.evidence ? ` (${issue.evidence})` : ""}`;
      issuesList.append(item);
    }
    summaryBox.hidden = false;
  }

  async function parseCsvFile(runAfter) {
    const fileInput = getInput("csv-file");
    const csvStatus = document.getElementById("csv-status");
    const summaryBox = document.getElementById("csv-summary");
    csvStatus.hidden = true;
    formError.hidden = true;
    const file = fileInput.files && fileInput.files[0];
    if (!file) {
      setCsvStatus("Choose a .csv file first.", "error");
      return;
    }
    let base;
    try {
      base = apiBase();
    } catch (error) {
      setCsvStatus(error instanceof Error ? error.message : "Enter a valid API address.", "error");
      return;
    }
    const parseBtn = getButton("parse-csv-button");
    const analyzeCsvBtn = getButton("analyze-csv-button");
    parseBtn.disabled = true;
    analyzeCsvBtn.disabled = true;
    try {
      const csvContent = await file.text();
      if (!csvContent.trim()) {
        throw new Error("The selected CSV file is empty.");
      }
      const payload = {
        csv_content: csvContent,
        experiment_start: getInput("csv-start").value.trim() || null,
        experiment_end: getInput("csv-end").value.trim() || null,
        expected_treatment_share: proportionValue(
          "expected-treatment-share",
          "Planned treatment allocation",
          1,
        ),
        user_id_column: getInput("csv-col-user").value.trim() || "user_id",
        group_column: getInput("csv-col-group").value.trim() || "group",
        conversion_column: getInput("csv-col-converted").value.trim() || "converted",
        timestamp_column: getInput("csv-col-timestamp").value.trim() || "timestamp",
      };
      const response = await fetch(`${base}/api/v1/ingestion/csv`, {
        method: "POST",
        headers: apiHeaders(true),
        body: JSON.stringify(payload),
      });
      if (!response.ok) {
        throw new Error(await responseError(response));
      }
      const body = await response.json();
      applyArmCounts("control", body.control);
      applyArmCounts("treatment", body.treatment);
      getInput("cross-group-count").value = String(body.cross_group_count || 0);
      renderCsvSummary(body);
      if (body.has_blocking_issues) {
        setCsvStatus("CSV parsed with blocking data-quality issues. Review the findings below.", "error");
      } else {
        setCsvStatus("CSV parsed and all group counts were filled automatically.", "success");
      }
      if (runAfter) {
        form.requestSubmit();
      }
    } catch (error) {
      summaryBox.hidden = true;
      setCsvStatus(error instanceof TypeError
        ? "Could not reach the API to parse the CSV. Check that it is running and CORS allows this origin."
        : (error instanceof Error ? error.message : "Could not parse the CSV file."), "error");
    } finally {
      parseBtn.disabled = false;
      analyzeCsvBtn.disabled = false;
    }
  }

  const analysisModeSelect = getSelect("analysis-mode");
  const preRegisteredCheckbox = getInput("pre-registered");
  const preregNotice = document.getElementById("prereg-notice");
  const switchExploratoryButton = getButton("switch-exploratory-button");

  function syncPreregNotice() {
    const mismatch = analysisModeSelect.value === "confirmatory" && !preRegisteredCheckbox.checked;
    preregNotice.hidden = !mismatch;
  }

  analysisModeSelect.addEventListener("change", () => {
    if (analysisModeSelect.value === "exploratory") {
      preRegisteredCheckbox.checked = false;
    } else {
      preRegisteredCheckbox.checked = true;
    }
    syncPreregNotice();
  });
  preRegisteredCheckbox.addEventListener("change", syncPreregNotice);
  switchExploratoryButton.addEventListener("click", () => {
    analysisModeSelect.value = "exploratory";
    syncPreregNotice();
  });
  syncPreregNotice();

  getButton("parse-csv-button").addEventListener("click", () => parseCsvFile(false));
  getButton("analyze-csv-button").addEventListener("click", () => parseCsvFile(true));

  function showExtendedResult(id, text, isError = false) {
    const box = document.getElementById(id);
    box.textContent = text;
    box.className = isError ? "extended-result result-error" : "extended-result";
    box.hidden = false;
  }

  getButton("run-continuous-btn").addEventListener("click", async () => {
    try {
      const base = apiBase();
      const mdeRaw = getInput("cont-mde").value.trim();
      const payload = {
        experiment_id: getInput("experiment-id").value.trim() || "continuous-experiment",
        metric_name: getInput("cont-metric-name").value.trim() || "metric",
        metric_direction: getSelect("cont-direction").value,
        mde_value: mdeRaw ? Number(mdeRaw) : null,
        control: {
          name: "control",
          count: numberValue("cont-ctrl-n", "Control count"),
          mean: Number(getInput("cont-ctrl-mean").value),
          std_dev: Number(getInput("cont-ctrl-sd").value),
        },
        treatment: {
          name: "treatment",
          count: numberValue("cont-trt-n", "Treatment count"),
          mean: Number(getInput("cont-trt-mean").value),
          std_dev: Number(getInput("cont-trt-sd").value),
        },
      };
      const response = await fetch(`${base}/api/v1/analyses/continuous`, {
        method: "POST",
        headers: apiHeaders(true),
        body: JSON.stringify(payload),
      });
      if (!response.ok) {
        throw new Error(await responseError(response));
      }
      const body = await response.json();
      showExtendedResult("continuous-result", `${body.explanation}\nVerdict: ${humanizeToken(body.verdict)} (${body.verdict})`);
    } catch (error) {
      showExtendedResult("continuous-result", error instanceof Error ? error.message : "Request failed.", true);
    }
  });

  getButton("run-continuous-csv-btn").addEventListener("click", async () => {
    try {
      const file = getInput("csv-file").files && getInput("csv-file").files[0];
      if (!file) {
        throw new Error("Upload a CSV file in section 02 first.");
      }
      const base = apiBase();
      const csvContent = await file.text();
      const mdeRaw = getInput("cont-mde").value.trim();
      const payload = {
        experiment_id: getInput("experiment-id").value.trim() || "continuous-csv",
        metric_name: getInput("cont-metric-name").value.trim() || "revenue",
        csv_content: csvContent,
        value_column: getInput("cont-csv-column").value.trim() || "revenue",
        group_column: getInput("csv-col-group").value.trim() || "group",
        metric_direction: getSelect("cont-direction").value,
        mde_value: mdeRaw ? Number(mdeRaw) : null,
      };
      const response = await fetch(`${base}/api/v1/analyses/continuous/csv`, {
        method: "POST",
        headers: apiHeaders(true),
        body: JSON.stringify(payload),
      });
      if (!response.ok) {
        throw new Error(await responseError(response));
      }
      const body = await response.json();
      showExtendedResult("continuous-result", `${body.explanation}\nSkipped non-numeric/blank rows: ${body.skipped_rows}`);
    } catch (error) {
      showExtendedResult("continuous-result", error instanceof Error ? error.message : "CSV analysis failed.", true);
    }
  });

  getButton("run-multiarm-btn").addEventListener("click", async () => {
    try {
      const base = apiBase();
      const payload = {
        experiment_id: getInput("experiment-id").value.trim() || "multi-arm-experiment",
        correction: getSelect("ma-correction").value,
        control: {
          name: "control",
          eligible_count: numberValue("ma-ctrl-n", "Control eligible"),
          success_count: numberValue("ma-ctrl-s", "Control conversions"),
        },
        variants: [
          {
            name: "variant_b",
            eligible_count: numberValue("ma-vb-n", "Variant B eligible"),
            success_count: numberValue("ma-vb-s", "Variant B conversions"),
          },
          {
            name: "variant_c",
            eligible_count: numberValue("ma-vc-n", "Variant C eligible"),
            success_count: numberValue("ma-vc-s", "Variant C conversions"),
          },
        ],
      };
      const response = await fetch(`${base}/api/v1/analyses/multi-arm`, {
        method: "POST",
        headers: apiHeaders(true),
        body: JSON.stringify(payload),
      });
      if (!response.ok) {
        throw new Error(await responseError(response));
      }
      const body = await response.json();
      const lines = [body.explanation];
      for (const comp of body.comparisons || []) {
        lines.push(`${comp.variant}: rate ${formatRate(comp.conversion_rate)}, lift ${formatRate(comp.absolute_lift)}, raw p=${numberFormat.format(comp.raw_p_value)}, adj p=${numberFormat.format(comp.adjusted_p_value)} (${comp.significant_after_correction ? "significant" : "not significant"})`);
      }
      showExtendedResult("multiarm-result", lines.join("\n"));
    } catch (error) {
      showExtendedResult("multiarm-result", error instanceof Error ? error.message : "Multi-arm analysis failed.", true);
    }
  });
  async function downloadSavedReport(base, runId, format) {
    const response = await fetch(`${base}/api/v1/reports/${runId}/${format}`, {
      method: "GET",
      headers: apiHeaders(false),
    });
    if (!response.ok) {
      throw new Error(await responseError(response));
    }
    const blob = await response.blob();
    const disposition = response.headers.get("Content-Disposition") || "";
    const nameMatch = disposition.match(/filename="?([^";]+)"?/i);
    const filename = (nameMatch ? nameMatch[1] : `report-${runId}.${format}`).replace(/[\\/:*?"<>|]/g, "-");
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    link.hidden = true;
    document.body.append(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  async function refreshHistory() {
    const list = document.getElementById("history-list");
    const status = document.getElementById("history-status");
    try {
      const base = apiBase();
      const response = await fetch(`${base}/api/v1/history?limit=25`, {
        method: "GET",
        headers: apiHeaders(false),
      });
      if (!response.ok) {
        throw new Error(await responseError(response));
      }
      const body = await response.json();
      const runs = body.runs || [];
      list.replaceChildren();
      if (runs.length === 0) {
        status.textContent = "No saved experiment runs yet. Run an analysis above to save it automatically.";
        return;
      }
      status.textContent = `Showing ${runs.length} saved run(s). Downloads serve stored reports without recalculating.`;
      for (const run of runs) {
        const item = document.createElement("li");
        item.className = "history-item";
        const info = document.createElement("div");
        const title = document.createElement("strong");
        title.textContent = `${run.experiment_id} (look #${run.look_number})`;
        const meta = document.createElement("div");
        meta.className = "history-meta";
        meta.textContent = `${run.analysis_status}${run.verdict ? ` · ${humanizeToken(run.verdict)}` : ""} · ${run.created_at}`;
        info.append(title, meta);

        const actions = document.createElement("div");
        actions.className = "history-actions";
        const jsonBtn = document.createElement("button");
        jsonBtn.type = "button";
        jsonBtn.textContent = "JSON";
        jsonBtn.addEventListener("click", () => downloadSavedReport(base, run.run_id, "json").catch((err) => {
          status.textContent = err instanceof Error ? err.message : "Could not download JSON report.";
        }));
        const htmlBtn = document.createElement("button");
        htmlBtn.type = "button";
        htmlBtn.textContent = "HTML";
        htmlBtn.addEventListener("click", () => downloadSavedReport(base, run.run_id, "html").catch((err) => {
          status.textContent = err instanceof Error ? err.message : "Could not download HTML report.";
        }));
        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.textContent = "Delete";
        delBtn.addEventListener("click", async () => {
          const delResp = await fetch(`${base}/api/v1/history/${run.run_id}`, {
            method: "DELETE",
            headers: apiHeaders(false),
          });
          if (delResp.ok) {
            refreshHistory();
          }
        });
        actions.append(jsonBtn, htmlBtn, delBtn);
        item.append(info, actions);
        list.append(item);
      }
    } catch (error) {
      status.textContent = error instanceof Error ? error.message : "Could not load history.";
    }
  }

  getButton("refresh-history-btn").addEventListener("click", refreshHistory);
})();
