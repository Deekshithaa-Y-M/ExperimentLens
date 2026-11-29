from experimentlens import AnalysisConfig, ArmCounts, BinaryExperimentInput
from experimentlens.analysis import analyze
from experimentlens.explanations import build_explanation
from experimentlens.models import (
    Direction,
    PreRegistrationStatus,
    Warning,
    WarningSeverity,
)
from experimentlens.reliability import (
    MultipleTestingContext,
    ReliabilityAuditContext,
    StoppingContext,
)


def _experiment(**config_overrides):
    config = AnalysisConfig(**config_overrides)
    return BinaryExperimentInput(
        "explanation-test",
        ArmCounts(1000, 1000, 1000, 100),
        ArmCounts(1000, 1000, 1000, 150),
        config,
    )


def test_explanation_distinguishes_significance_uncertainty_and_practical_impact():
    explanation = analyze(_experiment(absolute_mde=0.02)).explanation

    assert "compared with" in explanation["what_happened"]
    assert "percentage points" in explanation["difference"]
    assert "confidence interval" in explanation["uncertainty"]
    assert "not the probability that a hypothesis is true" in explanation["statistical_significance"]
    assert "practical threshold" in explanation["practical_significance"]
    assert "causality" in explanation["why_this_conclusion"]
    assert "p_value" in explanation["glossary"]
    assert {
        "what_happened",
        "difference",
        "uncertainty",
        "statistical_significance",
        "practical_significance",
        "warnings",
        "next_steps",
        "why_this_conclusion",
        "glossary",
    } == set(explanation)


def test_explanation_explains_every_warning_and_blocked_next_step():
    result = analyze(_experiment(absolute_mde=0.02))
    result.warnings.append(
        Warning(
            "test_warning",
            WarningSeverity.WARNING,
            "A test warning occurred.",
            "The test fixture triggered it.",
            "Review the fixture.",
        )
    )
    explanation = build_explanation(result)
    assert all(
        set(item) >= {
            "code",
            "category",
            "severity",
            "blocking",
            "what_it_means",
            "evidence",
            "what_to_do",
        }
        for item in explanation["warnings"]
    )


def test_explanation_includes_each_audit_finding_once_and_block_is_actionable():
    result = analyze(
        BinaryExperimentInput(
            "audit-explanation",
            ArmCounts(100, 101, 100, 10, duplicate_count=1, excluded_count=1),
            ArmCounts(100, 100, 100, 20),
            AnalysisConfig(pre_registration_status=PreRegistrationStatus.NOT_REGISTERED),
            ReliabilityAuditContext(
                multiple_testing=MultipleTestingContext(hypothesis_count=2),
                stopping=StoppingContext(interim_looks=1),
                cross_group_count=1,
            ),
        )
    )
    explanation = result.explanation
    codes = [warning["code"] for warning in explanation["warnings"]]
    assert result.analysis_status.value == "blocked"
    assert "duplicate_assignment" in codes
    assert "cross_group_contamination" in codes
    assert "multiple_testing_not_declared" in codes
    assert "unauthorized_interim_look" in codes
    assert "preregistration_missing" in codes
    assert len(codes) == len(set(codes))
    assert "reliability requirements were not satisfied" in explanation["what_happened"]
    assert "No confirmatory conclusion is issued" in explanation["why_this_conclusion"]
    assert "remediation" in explanation["next_steps"][0].lower()


def test_explanation_covers_exploratory_underpowered_and_zero_eligible_paths():
    exploratory = analyze(
        _experiment(
            pre_registration_status=PreRegistrationStatus.NOT_REGISTERED,
        )
    ).explanation
    assert "exploratory" in exploratory["what_happened"]
    assert any("hypothesis-generating" in step for step in exploratory["next_steps"])

    underpowered = analyze(
        BinaryExperimentInput(
            "underpowered-explanation",
            ArmCounts(10, 10, 10, 1),
            ArmCounts(10, 10, 10, 2),
            AnalysisConfig(absolute_mde=0.01),
        )
    ).explanation
    assert "planned design requirement" in underpowered["what_happened"]
    assert any("planned sample size" in step for step in underpowered["next_steps"])

    zero_eligible = analyze(
        BinaryExperimentInput(
            "zero-eligible-explanation",
            ArmCounts(0, 0, 0, 0),
            ArmCounts(10, 10, 10, 1),
        )
    ).explanation
    assert "cannot be estimated" in zero_eligible["what_happened"]
    assert "No confirmatory conclusion" in zero_eligible["why_this_conclusion"]


def test_directional_and_undefined_relative_lift_wording_is_safe():
    result = analyze(
        BinaryExperimentInput(
            "directional-explanation",
            ArmCounts(1000, 1000, 1000, 0),
            ArmCounts(1000, 1000, 1000, 30),
            AnalysisConfig(metric_direction=Direction.LOWER, mde_direction=Direction.LOWER),
        )
    )
    assert result.relative_lift is None
    assert "relative" not in result.explanation["difference"]
    assert "percentage points" in result.explanation["difference"]
