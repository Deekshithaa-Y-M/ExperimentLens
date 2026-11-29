"""Plain-English explanations for statistical analysis results.

The wording in this module is deliberately descriptive. It does not claim that
an observed difference was caused by treatment, and it keeps p-values separate
from confidence intervals and practical decision thresholds.
"""

from __future__ import annotations

from typing import Any

from .models import AnalysisResult, DesignStatus, EvidenceStatus, Verdict, WarningSeverity


def _percent(value: float | None, digits: int = 1) -> str:
    if value is None:
        return "not available"
    return f"{value * 100:.{digits}f}%"


def _percentage_points(value: float | None, digits: int = 1) -> str:
    if value is None:
        return "not available"
    return f"{value * 100:.{digits}f} percentage points"


def _p_value(value: float | None) -> str:
    if value is None:
        return "not available"
    if value < 0.001:
        return "less than 0.001"
    return f"{value:.3f}"


def _interval(result: AnalysisResult) -> str:
    interval = result.difference_interval
    if interval is None:
        return "not available"
    return (
        f"{_percentage_points(interval.lower)} to "
        f"{_percentage_points(interval.upper)}"
    )


def _practical_text(result: AnalysisResult) -> str:
    if result.absolute_lift is None or result.absolute_mde is None:
        return "Practical impact cannot be assessed because the effect is unavailable."
    effect = _percentage_points(result.absolute_lift)
    mde = _percentage_points(result.absolute_mde)
    if result.verdict == Verdict.STATISTICALLY_SIGNIFICANT_PRACTICALLY_WEAK:
        return (
            f"The observed difference is {effect}, but it does not reach the "
            f"pre-specified practical threshold of {mde}."
        )
    if result.verdict == Verdict.STATISTICALLY_SIGNIFICANT_PRACTICAL_IMPACT_UNCERTAIN:
        confidence = (
            f"{result.confidence_level:.0%}" if result.confidence_level is not None else "selected"
        )
        return (
            f"The observed difference is {effect}, while the {confidence} interval "
            f"does not establish that the practical threshold of {mde} is met."
        )
    if result.evidence_status == EvidenceStatus.NON_SIGNIFICANT:
        return (
            f"Compare the estimated difference with the pre-specified practical "
            f"threshold of {mde}; statistical non-significance does not prove there is no effect."
        )
    return f"The observed difference is {effect}; the practical threshold used for this analysis is {mde}."


def _significance_text(result: AnalysisResult) -> str:
    if result.p_value is None or result.alpha is None:
        return "Statistical significance could not be assessed."
    if result.p_value < result.alpha:
        return (
            f"The result is statistically significant under the selected test "
            f"(p {_p_value(result.p_value)}, compared with alpha {result.alpha:.3f}). "
            "This p-value is not the probability that a hypothesis is true."
        )
    return (
        f"The result is not statistically significant under the selected test "
        f"(p {_p_value(result.p_value)}, compared with alpha {result.alpha:.3f}). "
        "This does not prove that the groups are identical or that there is no effect."
    )


def _next_steps(result: AnalysisResult) -> list[str]:
    finding_codes = {
        finding.code
        for finding in (result.reliability_audit.findings if result.reliability_audit else ())
    }
    warning_codes = {warning.code for warning in result.warnings}
    if result.analysis_status.value == "blocked":
        return [
            "Resolve the blocking findings listed below using their evidence and remediation, then rerun the analysis."
        ]
    steps: list[str] = []
    if result.design_status == DesignStatus.UNDERPOWERED:
        steps.extend([
            "Collect the planned sample size before treating a non-significant result as evidence of no effect.",
            "Avoid an unqualified business recommendation while the design is underpowered.",
        ])
    if "power_planning_unavailable" in finding_codes or "planning_unavailable" in warning_codes:
        steps.append("Review the baseline, MDE, and allocation configuration before relying on power status.")
    if result.analysis_status.value == "exploratory":
        steps.extend([
            "Treat this result as hypothesis-generating.",
            "Pre-register a confirmatory follow-up before making a confirmatory claim.",
        ])
    if result.warnings or result.reliability.value == "review_recommended":
        steps.append("Review each warning's evidence and remediation before acting on the result.")
    if result.p_value is not None and result.alpha is not None and result.p_value < result.alpha:
        steps.append("Compare the confidence interval with the practical threshold before deciding.")
        steps.append("Do not claim causality beyond the experiment's design and assumptions.")
    if not steps:
        steps.append("Use the confidence interval and practical threshold together when making a decision.")
    return steps


def _warning_entries(result: AnalysisResult) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    seen_codes: set[str] = set()
    findings = result.reliability_audit.findings if result.reliability_audit else result.audit_findings
    for finding in findings:
        entries.append({
            "code": finding.code,
            "category": finding.category.value,
            "severity": finding.severity.value,
            "blocking": finding.blocking,
            "what_it_means": finding.message,
            "evidence": finding.evidence,
            "what_to_do": finding.remediation,
        })
        seen_codes.add(finding.code)
    for warning in result.warnings:
        if warning.code in seen_codes:
            continue
        entries.append({
            "code": warning.code,
            "category": "analysis",
            "severity": warning.severity.value,
            "blocking": warning.severity == WarningSeverity.BLOCKING,
            "what_it_means": warning.message,
            "evidence": warning.evidence,
            "what_to_do": warning.remediation,
        })
        seen_codes.add(warning.code)
    return entries


def _blocked_text(result: AnalysisResult, warnings: list[dict[str, Any]]) -> str:
    blocking = [entry for entry in warnings if entry["blocking"]]
    if not blocking:
        return "The analysis was blocked before a defensible statistical conclusion could be made."
    reasons = "; ".join(
        f"{entry['what_it_means']} Evidence: {entry['evidence']} Remediation: {entry['what_to_do']}"
        for entry in blocking
    )
    estimate_note = (
        " Conversion rates cannot be estimated because one or both arms have zero eligible units."
        if result.control_rate is None or result.treatment_rate is None
        else ""
    )
    return (
        f"The analysis was blocked because reliability requirements were not satisfied: "
        f"{reasons}.{estimate_note}"
    )


def _what_happened(result: AnalysisResult, warnings: list[dict[str, Any]]) -> str:
    if result.analysis_status.value == "blocked":
        return _blocked_text(result, warnings)
    if result.control_rate is None or result.treatment_rate is None:
        return (
            "The conversion rates cannot be estimated because one or both arms have "
            "zero eligible units."
        )
    text = (
        f"The treatment conversion rate was {_percent(result.treatment_rate)}, "
        f"compared with {_percent(result.control_rate)} for control."
    )
    if result.analysis_status.value == "exploratory":
        text += " This is an exploratory, hypothesis-generating analysis."
    if result.design_status == DesignStatus.UNDERPOWERED:
        text += " The observed sample is below the planned design requirement."
    if "power_planning_unavailable" in {entry["code"] for entry in warnings}:
        text += " Power planning is unavailable for this baseline or configuration."
    return text


def _why_text(result: AnalysisResult) -> str:
    if result.analysis_status.value == "blocked":
        return (
            "No confirmatory conclusion is issued because the reliability requirements "
            "were not satisfied. Resolve the blocking findings and rerun the analysis."
        )
    if result.p_value is None:
        return (
            "A statistical test could not be run, so no significance conclusion is issued. "
            "The available data may still support descriptive reporting."
        )
    if result.analysis_status.value == "exploratory":
        return (
            "This is hypothesis-generating evidence rather than a confirmatory conclusion. "
            "The result should be tested in a pre-registered follow-up."
        )
    return (
        "This conclusion combines the observed difference, its confidence interval, the "
        "selected statistical test and alpha threshold, the practical threshold, and the "
        "reliability checks. It describes evidence from this experiment; it does not "
        "establish causality beyond the experiment's design and assumptions."
    )


def build_explanation(result: AnalysisResult) -> dict[str, Any]:
    """Build the stable, UI-ready explanation contract for an analysis result."""
    warnings = _warning_entries(result)

    return {
        "what_happened": _what_happened(result, warnings),
        "difference": (
            f"The estimated treatment-minus-control difference is "
            f"{_percentage_points(result.absolute_lift)}"
            + (f" ({result.relative_lift * 100:.1f}% relative)" if result.relative_lift is not None else "")
            + "."
        ),
        "uncertainty": (
            f"The estimated {result.confidence_level:.0%} confidence interval for the "
            f"difference is {_interval(result)}. This describes uncertainty in the "
            "estimate; it is not a probability that the true value lies in this one interval."
            if result.confidence_level is not None
            else "Uncertainty could not be estimated."
        ),
        "statistical_significance": _significance_text(result),
        "practical_significance": _practical_text(result),
        "warnings": warnings,
        "next_steps": _next_steps(result),
        "why_this_conclusion": _why_text(result),
        "glossary": {
            "p_value": "How unusual results at least this extreme would be if the tested no-difference model were true; it is not the probability a hypothesis is true.",
            "confidence_interval": "A range produced by the selected method to show estimate precision under repeated-sampling assumptions.",
            "statistical_significance": "Whether the p-value is below the pre-selected alpha threshold.",
            "practical_significance": "Whether the effect is large enough to matter for the decision, based on the pre-specified threshold.",
        },
    }
