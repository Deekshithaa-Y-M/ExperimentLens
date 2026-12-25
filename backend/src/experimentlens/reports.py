"""Deterministic human-readable and machine-readable experiment reports."""

from __future__ import annotations

import html
import json
import math
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256

from . import __version__
from .compat import StrEnum
from .errors import ValidationError
from .models import (
    AnalysisResult,
    BinaryExperimentInput,
)

REPORT_FORMAT_VERSION = "1.0"
REPORT_GENERATION_IMPLEMENTATION_VERSION = "1.0"
REPORT_METHOD_VERSION = "1.0"


def safe_report_filename(identifier: object, extension: str) -> str:
    """Return an ASCII, basename-only report filename with no header-control characters."""
    if extension not in ("json", "html"):
        raise ValidationError("report extension is not supported")
    text = str(identifier)
    normalized = "".join(
        character if character.isascii() and (character.isalnum() or character in "._-")
        else "-"
        for character in text
    ).strip("-. ")
    basename = normalized or "experiment"
    if basename.upper() in {"CON", "PRN", "AUX", "NUL"} or basename.upper().startswith(
        ("COM", "LPT")
    ):
        basename = f"experiment-{basename}"
    return f"experimentlens-report-{basename}.{extension}"


def _utc_timestamp(value: datetime | None = None) -> str:
    timestamp = datetime.now(timezone.utc) if value is None else value
    if timestamp.tzinfo is None:
        raise ValidationError("timestamps must include a timezone")
    return timestamp.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _enum(value: object) -> str:
    return value.value if isinstance(value, StrEnum) else str(value)


def _finite_float(value: float | None, name: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError(f"{name} must be numeric or null")
    number = float(value)
    if not math.isfinite(number):
        raise ValidationError(f"{name} must be finite or null")
    return number


def _canonical_float(value: float) -> str:
    number = float(value)
    if not math.isfinite(number):
        raise ValidationError("canonical dataset values must be finite")
    if number == 0:
        return "0"
    return format(number, ".17g")


def _canonicalize(value: object) -> object:
    if isinstance(value, float):
        return _canonical_float(value)
    if isinstance(value, StrEnum):
        return value.value
    if isinstance(value, dict):
        return {str(key): _canonicalize(value[key]) for key in sorted(value, key=str)}
    if isinstance(value, (list, tuple)):
        return [_canonicalize(item) for item in value]
    return value


@dataclass(frozen=True)
class DatasetHash:
    algorithm: str
    canonicalization: str
    encoded_hash: str


@dataclass(frozen=True)
class ReportMetadata:
    report_format_version: str
    report_generation_implementation_version: str
    application_package_version: str
    analysis_method_version: str
    statistical_specification_version: str
    analysis_timestamp: str
    report_timestamp: str
    dataset_hash: DatasetHash
    rounding: str
    confirmatory_exploratory_or_blocked: str
    statistical_direction: str


@dataclass(frozen=True)
class ReportArtifact:
    """Typed in-memory report artifact."""

    metadata: ReportMetadata
    data: dict[str, object]
    html: str

    def to_dict(self) -> dict[str, object]:
        return _mapping(_json_safe(dict(self.data)))

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"), ensure_ascii=False)

    def download_filename(self) -> str:
        return safe_report_filename(self.data["experiment_id"], "json")


def canonical_experiment_payload(experiment: BinaryExperimentInput) -> dict[str, object]:
    """Return the hash input: counts and relevant configuration, never timestamps or display text."""
    if not isinstance(experiment, BinaryExperimentInput):
        raise ValidationError("experiment must be a BinaryExperimentInput")
    return {
        "experiment_id": experiment.experiment_id,
        "control": {
            "assignment_count": experiment.control.assignment_count,
            "records_received": experiment.control.records_received,
            "eligible_count": experiment.control.eligible_count,
            "success_count": experiment.control.success_count,
            "missing_count": experiment.control.missing_count,
            "invalid_count": experiment.control.invalid_count,
            "excluded_count": experiment.control.excluded_count,
            "duplicate_count": experiment.control.duplicate_count,
            "valid_count": experiment.control.valid_count,
            "cross_group_count": experiment.control.cross_group_count,
        },
        "treatment": {
            "assignment_count": experiment.treatment.assignment_count,
            "records_received": experiment.treatment.records_received,
            "eligible_count": experiment.treatment.eligible_count,
            "success_count": experiment.treatment.success_count,
            "missing_count": experiment.treatment.missing_count,
            "invalid_count": experiment.treatment.invalid_count,
            "excluded_count": experiment.treatment.excluded_count,
            "duplicate_count": experiment.treatment.duplicate_count,
            "valid_count": experiment.treatment.valid_count,
            "cross_group_count": experiment.treatment.cross_group_count,
        },
        "configuration": {
            "alpha": experiment.config.alpha,
            "confidence_level": experiment.config.confidence_level,
            "target_power": experiment.config.target_power,
            "expected_treatment_share": experiment.config.expected_treatment_share,
            "absolute_mde": experiment.config.absolute_mde,
            "metric_direction": experiment.config.metric_direction.value,
            "mde_direction": experiment.config.mde_direction.value,
            "exclusion_tolerance": experiment.config.exclusion_tolerance,
            "missingness_difference_tolerance": experiment.config.missingness_difference_tolerance,
            "srm_warning_threshold": experiment.config.srm_warning_threshold,
            "srm_blocking_p_value": experiment.config.srm_blocking_p_value,
            "pre_registration_status": experiment.config.pre_registration_status.value,
            "stopping_rule_status": experiment.config.stopping_rule_status,
        },
    }


def dataset_hash(experiment: BinaryExperimentInput) -> DatasetHash:
    canonical = _canonicalize(canonical_experiment_payload(experiment))
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return DatasetHash(
        algorithm="SHA-256",
        canonicalization=(
            "UTF-8 JSON; sorted object keys; arrays preserve field order; integers decimal; "
            "floats shortest round-trip with .17g normalized to zero; enums lowercase names"
        ),
        encoded_hash=sha256(encoded.encode("utf-8")).hexdigest(),
    )


def verify_dataset_hash(experiment: BinaryExperimentInput, expected: str) -> bool:
    if not isinstance(expected, str) or len(expected) != 64:
        return False
    return dataset_hash(experiment).encoded_hash == expected.lower()


def _json_safe(value: object) -> object:
    if isinstance(value, float):
        number = _finite_float(value, "report numeric field")
        return number
    if isinstance(value, StrEnum):
        return value.value
    if isinstance(value, dict):
        return {str(key): _json_safe(child) for key, child in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(child) for child in value]
    if value is None or isinstance(value, (str, int, bool)):
        return value
    if hasattr(value, "to_dict"):
        return _json_safe(value.to_dict())
    raise ValidationError("unsupported report value")


def _display(value: float | None) -> str:
    if value is None:
        return "N/A"
    if isinstance(value, float):
        if not math.isfinite(value):
            return "N/A"
        return f"{value:.6g}"
    return str(value)


def _escape(value: object) -> str:
    return html.escape(str(value), quote=True)


def _interval_data(interval: object) -> dict[str, float | None]:
    if interval is None:
        return {"lower": None, "upper": None}
    lower = getattr(interval, "lower", None)
    upper = getattr(interval, "upper", None)
    return {
        "lower": _finite_float(lower, "interval lower bound") if isinstance(lower, float) else None,
        "upper": _finite_float(upper, "interval upper bound") if isinstance(upper, float) else None,
    }


class ReportGenerationService:
    """Generate reports only from an existing typed analysis result."""

    def generate(
        self,
        experiment: BinaryExperimentInput,
        analysis: AnalysisResult,
        reason_codes: tuple[str, ...] | list[str] = (),
        *,
        analysis_timestamp: datetime | None = None,
        report_timestamp: datetime | None = None,
    ) -> ReportArtifact:
        if not isinstance(experiment, BinaryExperimentInput):
            raise ValidationError("experiment must be a BinaryExperimentInput")
        if not isinstance(analysis, AnalysisResult):
            raise ValidationError("analysis must be an AnalysisResult")
        if analysis.experiment_id != experiment.experiment_id:
            raise ValidationError("analysis experiment_id does not match report input")

        generated_at = _utc_timestamp(report_timestamp)
        analyzed_at = _utc_timestamp(analysis_timestamp) if analysis_timestamp is not None else generated_at
        hash_result = dataset_hash(experiment)
        status = _enum(analysis.analysis_status)
        direction = _enum(analysis.metric_direction)
        confirmatory_status = (
            "blocked" if status == "blocked"
            else "confirmatory" if status == "confirmatory"
            else "exploratory"
        )

        full_precision = {
            "control_rate": _finite_float(analysis.control_rate, "control_rate"),
            "treatment_rate": _finite_float(analysis.treatment_rate, "treatment_rate"),
            "absolute_lift": _finite_float(analysis.absolute_lift, "absolute_lift"),
            "relative_lift": _finite_float(analysis.relative_lift, "relative_lift"),
            "test_statistic": _finite_float(analysis.test_statistic, "test_statistic"),
            "degrees_of_freedom": analysis.degrees_of_freedom,
            "p_value": _finite_float(analysis.p_value, "p_value"),
            "alpha": _finite_float(analysis.alpha, "alpha"),
            "confidence_level": _finite_float(analysis.confidence_level, "confidence_level"),
            "planned_power": _finite_float(analysis.planned_power, "planned_power"),
            "srm_p_value": _finite_float(analysis.srm_p_value, "srm_p_value"),
        }
        control_interval = _interval_data(analysis.control_interval)
        treatment_interval = _interval_data(analysis.treatment_interval)
        difference_interval = _interval_data(analysis.difference_interval)
        warnings = [
            {
                "code": warning.code,
                "severity": _enum(warning.severity),
                "message": warning.message,
                "evidence": warning.evidence,
                "remediation": warning.remediation,
            }
            for warning in analysis.warnings
        ]
        blocking_warnings = [
            warning for warning in warnings
            if warning["severity"] == "blocking"
        ]
        data_quality = {
            "status": "blocked" if blocking_warnings or status == "blocked" else "pass",
            "blocking_failures": blocking_warnings,
            "non_blocking_warnings": [
                warning for warning in warnings
                if warning["severity"] != "blocking"
            ],
            "srm": {
                "status": "failure" if "srm_failure" in [warning["code"] for warning in warnings]
                else "available",
                "p_value": full_precision["srm_p_value"],
                "observed_treatment_share": _finite_float(
                    analysis.observed_treatment_share, "observed_treatment_share"
                ),
            },
            "sparse_table": analysis.selected_method == "fisher_exact",
            "degenerate_table": (
                analysis.control_rate is None or analysis.treatment_rate is None
            ),
            "invalid_or_missing_inputs": list(analysis.reasons),
            "analysis_timestamp": analyzed_at,
            "block_explanation": (
                "Data-quality or validity failures take precedence over statistical significance."
                if status == "blocked" else None
            ),
        }
        dataset_summary = {
            "control_assignment_count": experiment.control.assignment_count,
            "treatment_assignment_count": experiment.treatment.assignment_count,
            "control_conversion_count": experiment.control.success_count,
            "treatment_conversion_count": experiment.treatment.success_count,
            "control_conversion_rate": full_precision["control_rate"],
            "treatment_conversion_rate": full_precision["treatment_rate"],
            "total_assignments": (
                experiment.control.assignment_count + experiment.treatment.assignment_count
            ),
            "total_conversions": (
                experiment.control.success_count + experiment.treatment.success_count
            ),
            "sparse_table": data_quality["sparse_table"],
            "degenerate_table": data_quality["degenerate_table"],
            "validation_summary": {
                "records_received": analysis.records_received,
                "eligible_counts": analysis.eligible_counts,
                "excluded_counts": analysis.excluded_counts,
                "missing_counts": analysis.missing_counts,
                "invalid_counts": analysis.invalid_counts,
                "duplicate_counts": analysis.duplicate_counts,
                "exclusion_reasons": analysis.exclusion_reasons,
            },
        }
        configuration = {
            "direction": direction,
            "alpha": full_precision["alpha"],
            "confidence_level": full_precision["confidence_level"],
            "mde": experiment.config.absolute_mde,
            "mde_direction": _enum(experiment.config.mde_direction),
            "mode": confirmatory_status,
            "pre_registration_status": _enum(experiment.config.pre_registration_status),
            "target_power": experiment.config.target_power,
            "expected_treatment_share": experiment.config.expected_treatment_share,
            "sparse_method_selection": "fisher_exact",
            "standard_method_selection": "two_proportion_z",
            "stopping_rule_status": experiment.config.stopping_rule_status,
        }
        methodology = {
            "binary_conversion_rate": "x / eligible units",
            "absolute_lift": "treatment proportion minus control proportion",
            "relative_lift": "(treatment proportion minus control proportion) / control proportion",
            "interval_method": "Wilson for arm rates; Newcombe for the difference",
            "test_method": analysis.selected_method,
            "method_selection_reason": analysis.method_selection_reason,
            "srm_method": "chi-square goodness-of-fit against configured allocation",
            "power_method": analysis.planning_method,
            "specification_version": analysis.specification_version,
        }
        power = {
            "achieved_power": None,
            "target_power": full_precision["planned_power"],
            "alpha": full_precision["alpha"],
            "mde": experiment.config.absolute_mde,
            "required_control_sample_size": analysis.required_control_sample_size,
            "required_treatment_sample_size": analysis.required_treatment_sample_size,
            "direction": direction,
            "design_status": _enum(analysis.design_status),
            "planning_metadata": analysis.planning_metadata,
        }
        main_metrics: dict[str, float | str | None] = dict(full_precision)
        main_metrics["absolute_mde"] = experiment.config.absolute_mde
        main_metrics["decision_status"] = status
        main_metrics["verdict"] = (
            _enum(analysis.verdict) if analysis.verdict is not None else None
        )
        main_metrics["evidence_status"] = _enum(analysis.evidence_status)
        data = {
            "report_version": REPORT_FORMAT_VERSION,
            "analysis_method_version": REPORT_METHOD_VERSION,
            "application_package_version": __version__,
            "statistical_specification_version": analysis.specification_version,
            "report_generation_implementation_version": REPORT_GENERATION_IMPLEMENTATION_VERSION,
            "analysis_timestamp": analyzed_at,
            "report_timestamp": generated_at,
            "dataset_hash": {
                "algorithm": hash_result.algorithm,
                "canonicalization": hash_result.canonicalization,
                "encoded_hash": hash_result.encoded_hash,
            },
            "experiment_id": analysis.experiment_id,
            "dataset_summary": dataset_summary,
            "experiment_configuration": configuration,
            "data_quality_audit": data_quality,
            "statistical_methodology": methodology,
            "main_metrics": main_metrics,
            "confidence_intervals": {
                "control": control_interval,
                "treatment": treatment_interval,
                "difference": difference_interval,
                "confidence_level": full_precision["confidence_level"],
                "effect_arm_ordering": "control to treatment",
                "type": "Wilson / Newcombe",
            },
            "p_values": {
                "p_value": full_precision["p_value"],
                "alpha": full_precision["alpha"],
                "tail": "two-sided",
                "method": analysis.selected_method,
                "significant": (
                    full_precision["p_value"] is not None
                    and full_precision["alpha"] is not None
                    and full_precision["p_value"] < full_precision["alpha"]
                ),
                "exact_alpha_comparison": "p_value < alpha",
            },
            "power_analysis": power,
            "warnings": warnings,
            "reason_codes": sorted(set(reason_codes)),
            "decision": {
                "final_status": status,
                "verdict": _enum(analysis.verdict) if analysis.verdict is not None else None,
                "direction": direction,
                "interpretation": confirmatory_status,
                "data_quality_precedence": (
                    "A blocking data-quality failure overrides statistical significance."
                    if status == "blocked"
                    else "Data quality did not block the analysis."
                ),
                "full_precision_evidence": full_precision,
                "structured_reason_codes": sorted(set(reason_codes)),
                "human_readable": analysis.explanation.get("why_this_conclusion")
                if isinstance(analysis.explanation.get("why_this_conclusion"), str)
                else "The report represents the existing typed analysis result.",
                "mde_equality_semantics": "higher/lower/either rules use full precision.",
            },
            "limitations": [
                "Version 1 supports binary two-arm randomized experiments.",
                "Sparse tables use Fisher exact testing; intervals and z-testing have normal-approximation limitations.",
                "Relative lift is descriptive and unavailable when control conversion rate is zero.",
                "Power planning depends on the configured baseline, MDE, allocation, and assumptions.",
                "Native PDF export is not implemented; use print-friendly HTML.",
                "Rounding is presentation-only and never used for decision fields.",
            ],
            "reproducibility_metadata": {
                "report_format_version": REPORT_FORMAT_VERSION,
                "report_generation_implementation_version": REPORT_GENERATION_IMPLEMENTATION_VERSION,
                "dataset_hash_algorithm": hash_result.algorithm,
                "dataset_hash": hash_result.encoded_hash,
                "canonicalization": hash_result.canonicalization,
                "analysis_timestamp": analyzed_at,
                "report_timestamp": generated_at,
                "application_package_version": __version__,
                "analysis_method_version": REPORT_METHOD_VERSION,
                "statistical_specification_version": analysis.specification_version,
                "configuration": configuration,
                "random_seed": analysis.reproducibility.get("random_seed"),
                "rounding_is_presentation_only": True,
                "confirmatory_exploratory_or_blocked": confirmatory_status,
                "statistical_direction": direction,
            },
            "reliability_audit": (
                analysis.reliability_audit.to_dict()
                if analysis.reliability_audit is not None
                else None
            ),
        }
        safe_data = _mapping(_json_safe(data))
        return ReportArtifact(
            metadata=ReportMetadata(
                report_format_version=REPORT_FORMAT_VERSION,
                report_generation_implementation_version=REPORT_GENERATION_IMPLEMENTATION_VERSION,
                application_package_version=__version__,
                analysis_method_version=REPORT_METHOD_VERSION,
                statistical_specification_version=analysis.specification_version,
                analysis_timestamp=analyzed_at,
                report_timestamp=generated_at,
                dataset_hash=hash_result,
                rounding="Presentation values use six significant digits; machine values retain full precision.",
                confirmatory_exploratory_or_blocked=confirmatory_status,
                statistical_direction=direction,
            ),
            data=safe_data,
            html=_render_html(safe_data),
        )


def _mapping(value: object) -> dict[str, object]:
    if isinstance(value, dict):
        return {str(key): child for key, child in value.items()}
    return {}


def _table(title: str, value: object) -> str:
    rows: list[str] = []
    if isinstance(value, dict):
        for key in sorted(value, key=str):
            child = value[key]
            if isinstance(child, (dict, list)):
                rendered = _escape(
                    json.dumps(child, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
                )
            else:
                rendered = _escape(
                    "N/A" if child is None else child
                )
            rows.append(
                f"<tr><th scope=\"row\">{_escape(key.replace('_', ' ').title())}</th>"
                f"<td>{rendered}</td></tr>"
            )
    elif isinstance(value, list):
        for index, child in enumerate(value, start=1):
            rows.append(
                f"<tr><th scope=\"row\">Item {index}</th>"
                f"<td>{_escape(json.dumps(child, sort_keys=True, ensure_ascii=False) if isinstance(child, (dict, list)) else ('N/A' if child is None else child))}</td></tr>"
            )
    else:
        rows.append(
            f"<tr><th scope=\"row\">Value</th><td>{_escape('N/A' if value is None else value)}</td></tr>"
        )
    return (
        f"<table><caption>{_escape(title)}</caption>"
        "<thead><tr><th scope=\"col\">Field</th><th scope=\"col\">Value</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table>"
    )


def _render_html(data: dict[str, object]) -> str:
    experiment_id = _escape(data.get("experiment_id", "unknown"))
    decision = _mapping(data.get("decision"))
    status = _escape(decision.get("final_status", "unknown"))
    metadata = _mapping(data.get("reproducibility_metadata"))
    dataset_hash = _mapping(data.get("dataset_hash"))
    sections = [
        ("Experiment overview", _table("Experiment overview", {
            "experiment_id": data.get("experiment_id"),
            "report_version": data.get("report_version"),
            "analysis_status": decision.get("final_status"),
            "verdict": decision.get("verdict"),
            "interpretation": decision.get("interpretation"),
            "statistical_direction": decision.get("direction"),
        })),
        ("Dataset summary", _table("Dataset summary", data.get("dataset_summary"))),
        ("Experiment configuration", _table("Experiment configuration", data.get("experiment_configuration"))),
        ("Data-quality audit", _table("Data-quality audit", data.get("data_quality_audit"))),
        ("Statistical methodology", _table("Statistical methodology", data.get("statistical_methodology"))),
        ("Main metrics", _table("Main metrics", data.get("main_metrics"))),
        ("Confidence intervals", _table("Confidence intervals", data.get("confidence_intervals"))),
        ("p-values", _table("p-values", data.get("p_values"))),
        ("Power analysis", _table("Power analysis", data.get("power_analysis"))),
        ("Reliability warnings", _table("Reliability warnings", data.get("warnings"))),
        ("Decision", _table("Decision", decision)),
        ("Limitations", _table("Limitations", data.get("limitations"))),
        ("Reproducibility metadata", _table("Reproducibility metadata", {
            **metadata,
            "dataset_hash_algorithm": dataset_hash.get("algorithm"),
            "dataset_hash_encoded": dataset_hash.get("encoded_hash"),
        })),
    ]
    section_html = "".join(
        f"<section id=\"{_escape(title.lower().replace(' ', '-').replace('p-values', 'p-values'))}\" "
        f"aria-labelledby=\"heading-{index}\"><h2 id=\"heading-{index}\">{_escape(title)}</h2>{body}</section>"
        for index, (title, body) in enumerate(sections, start=1)
    )
    return (
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
        "<title>ExperimentLens Analysis Report</title>"
        "<style>"
        "body{font-family:system-ui,-apple-system,'Segoe UI',sans-serif;color:#111827;"
        "background:#fff;line-height:1.5;margin:0;padding:2rem}"
        "main{max-width:960px;margin:auto}h1,h2{color:#111827}"
        "h1{font-size:2rem}h2{margin-top:2rem;border-bottom:1px solid #d1d5db;padding-bottom:.25rem}"
        "table{border-collapse:collapse;width:100%;margin:.75rem 0}"
        "caption{text-align:left;font-weight:700;margin-bottom:.5rem}"
        "th,td{border:1px solid #d1d5db;padding:.5rem;text-align:left;vertical-align:top}"
        "thead th{background:#f3f4f6}tr:nth-child(even) td{background:#fafafa}"
        ".status{font-weight:700}.metadata{color:#374151}"
        "@media print{body{padding:0}section{break-inside:auto}table{break-inside:avoid}"
        "thead{display:table-header-group}a{color:#111827;text-decoration:none}}"
        "@media(max-width:700px){body{padding:.75rem}table,tbody,tr,th,td{display:block}"
        "thead{display:none}tr{margin-bottom:.5rem}th{background:#f3f4f6}}"
        "</style></head><body><main>"
        "<header><h1>ExperimentLens Analysis Report</h1>"
        f"<p class=\"status\">Analysis status: {status}</p>"
        f"<p>Experiment: {experiment_id}</p>"
        f"<p class=\"metadata\">Report version: {_escape(data.get('report_version'))}</p></header>"
        f"{section_html}</main></body></html>"
    )

