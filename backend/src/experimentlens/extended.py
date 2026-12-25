"""Extended statistical analyses: continuous metrics, guardrails, and multi-arm tests."""

from __future__ import annotations

import csv
import io
import math
from dataclasses import dataclass
from typing import Literal

from scipy import stats

from .errors import ValidationError
from .intervals import newcombe_interval
from .models import Direction
from .tests import two_proportion_test

CorrectionMethod = Literal["holm", "bonferroni", "bh"]


def _validate_prob(value: float, name: str) -> float:
    if isinstance(value, bool) or not math.isfinite(value) or not 0 < value < 1:
        raise ValidationError(f"{name} must be finite and strictly between 0 and 1.")
    return float(value)


def _validate_finite(value: float, name: str) -> float:
    if isinstance(value, bool) or not math.isfinite(value):
        raise ValidationError(f"{name} must be finite.")
    return float(value)


@dataclass(frozen=True)
class ContinuousArmSummary:
    """Summary statistics for one arm of a continuous metric."""

    name: str
    count: int
    mean: float
    std_dev: float

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValidationError("Arm name must not be blank.")
        if isinstance(self.count, bool) or not isinstance(self.count, int) or self.count < 2:
            raise ValidationError(f"Arm '{self.name}' requires at least 2 observations.")
        _validate_finite(self.mean, f"{self.name}.mean")
        _validate_finite(self.std_dev, f"{self.name}.std_dev")
        if self.std_dev < 0:
            raise ValidationError(f"{self.name}.std_dev cannot be negative.")


@dataclass(frozen=True)
class BinaryArmSimple:
    """Compact counts for multi-arm or guardrail binary comparisons."""

    name: str
    eligible_count: int
    success_count: int

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValidationError("Arm name must not be blank.")
        if isinstance(self.eligible_count, bool) or self.eligible_count < 1:
            raise ValidationError(f"Arm '{self.name}' requires at least 1 eligible user.")
        if (
            isinstance(self.success_count, bool)
            or self.success_count < 0
            or self.success_count > self.eligible_count
        ):
            raise ValidationError(
                f"Arm '{self.name}' success_count must be between 0 and eligible_count."
            )


def _welch_df(n1: int, s1: float, n2: int, s2: float) -> float:
    v1 = (s1 * s1) / n1
    v2 = (s2 * s2) / n2
    denom = ((v1 * v1) / (n1 - 1)) + ((v2 * v2) / (n2 - 1))
    if denom == 0:
        return float(n1 + n2 - 2)
    return ((v1 + v2) ** 2) / denom


def _continuous_verdict(
    *,
    p_value: float,
    alpha: float,
    diff: float,
    ci_lower: float,
    ci_upper: float,
    mde: float | None,
    direction: Direction,
) -> str:
    if p_value >= alpha:
        return "inconclusive"
    if mde is None:
        if direction == Direction.LOWER:
            return "positive_result" if diff < 0 else "negative_result"
        return "positive_result" if diff > 0 else "negative_result"
    if direction == Direction.LOWER:
        point_ok = diff <= -mde
        ci_ok = ci_upper <= -mde
        favorable = diff < 0
    elif direction == Direction.HIGHER:
        point_ok = diff >= mde
        ci_ok = ci_lower >= mde
        favorable = diff > 0
    else:
        point_ok = abs(diff) >= mde
        ci_ok = ci_lower >= mde or ci_upper <= -mde
        favorable = diff > 0
    if not point_ok:
        return "statistically_significant_practically_weak"
    if not ci_ok:
        return "statistically_significant_practical_impact_uncertain"
    return "positive_result" if favorable else "negative_result"


def analyze_continuous(
    *,
    experiment_id: str,
    metric_name: str,
    control: ContinuousArmSummary,
    treatment: ContinuousArmSummary,
    alpha: float = 0.05,
    confidence_level: float = 0.95,
    mde_value: float | None = None,
    metric_direction: Direction = Direction.HIGHER,
) -> dict[str, object]:
    """Compare two arms on a continuous metric using Welch's two-sample t-test."""
    if not experiment_id.strip():
        raise ValidationError("experiment_id is required.")
    if not metric_name.strip():
        raise ValidationError("metric_name is required.")
    _validate_prob(alpha, "alpha")
    _validate_prob(confidence_level, "confidence_level")
    if mde_value is not None:
        _validate_finite(mde_value, "mde_value")
        if mde_value <= 0:
            raise ValidationError("mde_value must be greater than zero.")

    diff = treatment.mean - control.mean
    rel_lift = (diff / control.mean) if control.mean != 0 else None
    se = math.sqrt(
        (control.std_dev ** 2) / control.count
        + (treatment.std_dev ** 2) / treatment.count
    )
    df = _welch_df(control.count, control.std_dev, treatment.count, treatment.std_dev)

    if se == 0:
        t_stat = 0.0 if diff == 0 else math.copysign(math.inf, diff)
        p_value = 1.0 if diff == 0 else 0.0
        ci_lower = diff
        ci_upper = diff
        method = "welch_t_degenerate_zero_variance"
    else:
        test = stats.ttest_ind_from_stats(
            mean1=treatment.mean,
            std1=treatment.std_dev,
            nobs1=treatment.count,
            mean2=control.mean,
            std2=control.std_dev,
            nobs2=control.count,
            equal_var=False,
        )
        t_stat = float(test.statistic)
        p_value = float(test.pvalue)
        t_crit = float(stats.t.ppf(0.5 + confidence_level / 2.0, df))
        ci_lower = diff - t_crit * se
        ci_upper = diff + t_crit * se
        method = "welch_t_test"

    verdict = _continuous_verdict(
        p_value=p_value,
        alpha=alpha,
        diff=diff,
        ci_lower=ci_lower,
        ci_upper=ci_upper,
        mde=mde_value,
        direction=metric_direction,
    )
    rel_text = f" ({rel_lift * 100:.2f}% relative)" if rel_lift is not None else ""
    explanation = (
        f"For '{metric_name}', {treatment.name} averaged {treatment.mean:.4g} vs "
        f"{control.mean:.4g} for {control.name} — a difference of {diff:+.4g}{rel_text} "
        f"({confidence_level:.0%} CI: {ci_lower:.4g} to {ci_upper:.4g}, "
        f"Welch's t-test p={p_value:.4g}). Verdict: {verdict.replace('_', ' ')}."
    )
    if not math.isfinite(t_stat):
        t_stat_out: float | None = None
    else:
        t_stat_out = t_stat
    return {
        "experiment_id": experiment_id,
        "metric_name": metric_name,
        "metric_type": "continuous",
        "metric_direction": metric_direction.value,
        "selected_method": method,
        "control": {
            "name": control.name,
            "count": control.count,
            "mean": control.mean,
            "std_dev": control.std_dev,
        },
        "treatment": {
            "name": treatment.name,
            "count": treatment.count,
            "mean": treatment.mean,
            "std_dev": treatment.std_dev,
        },
        "absolute_difference": diff,
        "relative_lift": rel_lift,
        "standard_error": se,
        "degrees_of_freedom": df,
        "confidence_level": confidence_level,
        "difference_interval": {"lower": ci_lower, "upper": ci_upper},
        "t_statistic": t_stat_out,
        "p_value": p_value,
        "alpha": alpha,
        "mde_value": mde_value,
        "statistically_significant": p_value < alpha,
        "verdict": verdict,
        "explanation": explanation,
    }


def extract_continuous_from_csv(
    csv_content: str,
    *,
    value_column: str = "revenue",
    group_column: str = "group",
    control_label: str = "control",
    treatment_label: str = "treatment",
) -> tuple[ContinuousArmSummary, ContinuousArmSummary, int]:
    """Extract numeric per-arm summary statistics from a user-level CSV."""
    try:
        reader = csv.DictReader(io.StringIO(csv_content, newline=""))
        fields = list(reader.fieldnames or [])
    except csv.Error as exc:
        raise ValidationError("Malformed CSV input.") from exc
    if value_column not in fields or group_column not in fields:
        raise ValidationError(
            f"CSV must contain both '{group_column}' and '{value_column}' columns."
        )

    buckets: dict[str, list[float]] = {control_label: [], treatment_label: []}
    skipped = 0
    for row in reader:
        grp = (row.get(group_column) or "").strip()
        raw_val = (row.get(value_column) or "").strip()
        if grp not in buckets:
            continue
        if not raw_val:
            skipped += 1
            continue
        try:
            num = float(raw_val)
        except ValueError:
            skipped += 1
            continue
        if not math.isfinite(num):
            skipped += 1
            continue
        buckets[grp].append(num)

    def _summarize(name: str, values: list[float]) -> ContinuousArmSummary:
        n = len(values)
        if n < 2:
            raise ValidationError(
                f"Group '{name}' needs at least 2 valid numeric values in '{value_column}'."
            )
        mean = sum(values) / n
        variance = sum((x - mean) ** 2 for x in values) / (n - 1)
        return ContinuousArmSummary(name=name, count=n, mean=mean, std_dev=math.sqrt(variance))

    return (
        _summarize(control_label, buckets[control_label]),
        _summarize(treatment_label, buckets[treatment_label]),
        skipped,
    )


def adjust_p_values(p_values: list[float], method: CorrectionMethod = "holm") -> list[float]:
    """Adjust a family of raw p-values for multiple comparisons."""
    m = len(p_values)
    if m == 0:
        return []
    for p in p_values:
        if not math.isfinite(p) or not 0 <= p <= 1:
            raise ValidationError("All p-values must be finite and in [0, 1].")
    if method == "bonferroni":
        return [min(1.0, p * m) for p in p_values]

    indexed = sorted(enumerate(p_values), key=lambda pair: pair[1])
    adjusted = [0.0] * m
    if method == "holm":
        running_max = 0.0
        for rank, (orig_idx, p) in enumerate(indexed):
            val = min(1.0, p * (m - rank))
            running_max = max(running_max, val)
            adjusted[orig_idx] = running_max
        return adjusted

    if method == "bh":
        running_min = 1.0
        for rank_rev in range(m - 1, -1, -1):
            orig_idx, p = indexed[rank_rev]
            val = min(1.0, p * m / (rank_rev + 1))
            running_min = min(running_min, val)
            adjusted[orig_idx] = running_min
        return adjusted

    raise ValidationError(f"Unsupported correction method: {method}")


def analyze_multi_arm_binary(
    *,
    experiment_id: str,
    control: BinaryArmSimple,
    variants: list[BinaryArmSimple],
    alpha: float = 0.05,
    confidence_level: float = 0.95,
    correction: CorrectionMethod = "holm",
) -> dict[str, object]:
    """Analyze an A/B/C+ binary conversion experiment vs. control with correction."""
    if not experiment_id.strip():
        raise ValidationError("experiment_id is required.")
    if len(variants) < 1:
        raise ValidationError("Provide at least one treatment variant.")
    names = [control.name, *(v.name for v in variants)]
    if len(set(names)) != len(names):
        raise ValidationError("All arm names must be unique.")
    _validate_prob(alpha, "alpha")
    _validate_prob(confidence_level, "confidence_level")

    # Omnibus chi-square test across all arms
    table = [
        [control.success_count, control.eligible_count - control.success_count],
        *[[v.success_count, v.eligible_count - v.success_count] for v in variants],
    ]
    all_zero = all(row[0] == 0 for row in table)
    all_full = all(row[1] == 0 for row in table)
    if all_zero or all_full:
        omnibus_stat = 0.0
        omnibus_p = 1.0
        omnibus_df = len(variants)
    else:
        chi2, p_val, dof, _ = stats.chi2_contingency(table, correction=False)
        omnibus_stat = float(chi2)
        omnibus_p = float(p_val)
        omnibus_df = int(dof)

    raw_ps: list[float] = []
    comparisons: list[dict[str, object]] = []
    control_rate = control.success_count / control.eligible_count
    for variant in variants:
        test = two_proportion_test(
            control.success_count,
            control.eligible_count,
            variant.success_count,
            variant.eligible_count,
        )
        interval = newcombe_interval(
            control.success_count,
            control.eligible_count,
            variant.success_count,
            variant.eligible_count,
            confidence_level,
        )
        var_rate = variant.success_count / variant.eligible_count
        diff = var_rate - control_rate
        diff_ci = (
            {"lower": interval.lower, "upper": interval.upper}
            if interval is not None
            else None
        )
        raw_ps.append(test.p_value)
        comparisons.append({
            "variant": variant.name,
            "eligible_count": variant.eligible_count,
            "success_count": variant.success_count,
            "conversion_rate": var_rate,
            "control_rate": control_rate,
            "absolute_lift": diff,
            "relative_lift": (diff / control_rate) if control_rate != 0 else None,
            "difference_interval": diff_ci,
            "method": test.method,
            "raw_p_value": test.p_value,
        })

    adjusted_ps = adjust_p_values(raw_ps, correction)
    winners: list[str] = []
    for comp, adj_p in zip(comparisons, adjusted_ps, strict=True):
        comp["adjusted_p_value"] = adj_p
        comp["significant_after_correction"] = adj_p < alpha
        if adj_p < alpha and isinstance(comp["absolute_lift"], float) and comp["absolute_lift"] > 0:
            winners.append(str(comp["variant"]))

    summary = (
        f"Evaluated {len(variants) + 1} arms ({control.name} vs "
        f"{', '.join(v.name for v in variants)}) using {correction} correction. "
        f"Omnibus chi-square p={omnibus_p:.4g}. "
        + (
            f"Variants beating control after correction: {', '.join(winners)}."
            if winners
            else "No variant beat control after multiple-testing correction."
        )
    )
    return {
        "experiment_id": experiment_id,
        "metric_type": "binary",
        "correction_method": correction,
        "alpha": alpha,
        "confidence_level": confidence_level,
        "omnibus_test": {
            "method": "chi_square_independence",
            "statistic": omnibus_stat,
            "degrees_of_freedom": omnibus_df,
            "p_value": omnibus_p,
            "significant": omnibus_p < alpha,
        },
        "control": {
            "name": control.name,
            "eligible_count": control.eligible_count,
            "success_count": control.success_count,
            "conversion_rate": control_rate,
        },
        "comparisons": comparisons,
        "winning_variants": winners,
        "explanation": summary,
    }


def evaluate_guardrails(
    guardrails: list[dict[str, object]],
    *,
    alpha: float = 0.05,
) -> dict[str, object]:
    """Evaluate secondary guardrail metrics for unwanted regressions."""
    results: list[dict[str, object]] = []
    any_regression = False
    for item in guardrails:
        name = str(item["name"])
        direction = Direction(str(item.get("direction", "higher")))
        metric_type = str(item["metric_type"])
        max_regression = item.get("max_regression")
        if metric_type == "continuous":
            ctrl_dict = item["control"]
            trt_dict = item["treatment"]
            assert isinstance(ctrl_dict, dict) and isinstance(trt_dict, dict)
            res = analyze_continuous(
                experiment_id="guardrail",
                metric_name=name,
                control=ContinuousArmSummary(
                    name="control",
                    count=int(ctrl_dict["count"]),
                    mean=float(ctrl_dict["mean"]),
                    std_dev=float(ctrl_dict["std_dev"]),
                ),
                treatment=ContinuousArmSummary(
                    name="treatment",
                    count=int(trt_dict["count"]),
                    mean=float(trt_dict["mean"]),
                    std_dev=float(trt_dict["std_dev"]),
                ),
                alpha=alpha,
                metric_direction=direction,
            )
            diff = float(res["absolute_difference"])  # type: ignore[arg-type]
            p_val = float(res["p_value"])  # type: ignore[arg-type]
        elif metric_type == "binary":
            ctrl_dict = item["control"]
            trt_dict = item["treatment"]
            assert isinstance(ctrl_dict, dict) and isinstance(trt_dict, dict)
            c_n, c_s = int(ctrl_dict["eligible_count"]), int(ctrl_dict["success_count"])
            t_n, t_s = int(trt_dict["eligible_count"]), int(trt_dict["success_count"])
            if c_n < 1 or t_n < 1:
                raise ValidationError(f"Guardrail '{name}' needs eligible users in both arms.")
            test = two_proportion_test(c_s, c_n, t_s, t_n)
            diff = (t_s / t_n) - (c_s / c_n)
            p_val = test.p_value
        else:
            raise ValidationError(f"Unsupported guardrail metric_type: {metric_type}")

        adverse = (diff < 0) if direction == Direction.HIGHER else (diff > 0)
        magnitude = abs(diff)
        exceeds_limit = (
            isinstance(max_regression, (int, float))
            and not isinstance(max_regression, bool)
            and magnitude > float(max_regression)
        )
        regressed = adverse and p_val < alpha and (max_regression is None or exceeds_limit)
        if regressed:
            any_regression = True
        results.append({
            "name": name,
            "metric_type": metric_type,
            "direction": direction.value,
            "difference": diff,
            "p_value": p_val,
            "statistically_significant": p_val < alpha,
            "adverse_direction": adverse,
            "status": "failed" if regressed else ("warning" if adverse and p_val < alpha else "passed"),
        })

    return {
        "overall_status": "failed" if any_regression else "passed",
        "guardrails": results,
    }
