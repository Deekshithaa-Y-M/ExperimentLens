import json
import math
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from experimentlens import (
    AnalysisConfig,
    ArmCounts,
    BinaryExperimentInput,
    Direction,
)
from experimentlens.analysis import analyze
from experimentlens.api import app
from experimentlens.reports import (
    ReportGenerationService,
    canonical_experiment_payload,
    dataset_hash,
    verify_dataset_hash,
)


def experiment() -> BinaryExperimentInput:
    return BinaryExperimentInput(
        experiment_id="report-example",
        control=ArmCounts(
            assignment_count=1000,
            records_received=1000,
            eligible_count=1000,
            success_count=100,
        ),
        treatment=ArmCounts(
            assignment_count=1000,
            records_received=1000,
            eligible_count=1000,
            success_count=150,
        ),
        config=AnalysisConfig(alpha=0.05, absolute_mde=0.02, metric_direction=Direction.HIGHER),
    )


def fixed_report(experiment_input=None):
    experiment_input = experiment() if experiment_input is None else experiment_input
    result = analyze(experiment_input)
    timestamp = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
    return ReportGenerationService().generate(
        experiment_input,
        result,
        ("method_two_proportion_z", "statistically_significant"),
        analysis_timestamp=timestamp,
        report_timestamp=timestamp,
    )


def test_report_contains_required_sections_and_machine_values():
    artifact = fixed_report()
    required = (
        "Experiment overview",
        "Dataset summary",
        "Experiment configuration",
        "Data-quality audit",
        "Statistical methodology",
        "Main metrics",
        "Confidence intervals",
        "p-values",
        "Power analysis",
        "Reliability warnings",
        "Decision",
        "Limitations",
        "Reproducibility metadata",
    )
    assert all(section in artifact.html for section in required)
    assert artifact.data["dataset_hash"]["encoded_hash"]
    assert artifact.data["main_metrics"]["control_rate"] == 0.1
    assert artifact.data["main_metrics"]["treatment_rate"] == 0.15
    assert artifact.data["decision"]["final_status"] == "confirmatory"
    assert artifact.data["p_values"]["significant"] is True


def test_hash_is_stable_canonical_and_verifiable():
    experiment_input = experiment()
    first = dataset_hash(experiment_input)
    second = dataset_hash(experiment_input)
    assert first == second
    assert len(first.encoded_hash) == 64
    assert verify_dataset_hash(experiment_input, first.encoded_hash)
    assert not verify_dataset_hash(experiment_input, "0" * 63)
    canonical = canonical_experiment_payload(experiment_input)
    assert "timestamp" not in json.dumps(canonical, sort_keys=True)
    assert canonical["configuration"]["metric_direction"] == "higher"


def test_fixed_metadata_generates_byte_stable_json():
    first = fixed_report()
    second = fixed_report()
    assert first.to_json() == second.to_json()
    assert first.to_json().endswith("}")
    parsed = json.loads(first.to_json())
    assert parsed["analysis_timestamp"] == "2026-01-02T03:04:05.000000Z"
    assert parsed["report_timestamp"] == "2026-01-02T03:04:05.000000Z"


def test_html_escapes_user_controlled_text():
    experiment_input = experiment()
    experiment_input = BinaryExperimentInput(
        experiment_id="<script>alert('x')</script>",
        control=experiment_input.control,
        treatment=experiment_input.treatment,
        config=experiment_input.config,
    )
    artifact = fixed_report(experiment_input)
    assert "<script>" not in artifact.html
    assert "&lt;script&gt;" in artifact.html


def test_blocked_quality_failure_precedes_significance():
    experiment_input = experiment()
    experiment_input = BinaryExperimentInput(
        experiment_id="blocked-report",
        control=ArmCounts(
            assignment_count=100,
            records_received=100,
            eligible_count=94,
            success_count=10,
            excluded_count=6,
        ),
        treatment=experiment_input.treatment,
        config=experiment_input.config,
    )
    result = analyze(experiment_input)
    artifact = ReportGenerationService().generate(
        experiment_input,
        result,
        ("exclusion_rate_exceeded", "data_quality_blocked"),
    )
    assert artifact.data["decision"]["final_status"] == "blocked"
    assert "overrides statistical significance" in artifact.data["decision"]["data_quality_precedence"]
    assert "statistically significant" not in artifact.html.lower()


def test_nonfinite_values_are_rejected():
    experiment_input = experiment()
    result = analyze(experiment_input)
    result.control_rate = math.inf
    try:
        ReportGenerationService().generate(experiment_input, result)
    except ValueError as error:
        assert "finite" in str(error)
    else:
        raise AssertionError("non-finite report values must be rejected")


def test_api_json_and_html_report_routes():
    payload = {
        "experiment_id": "api-report",
        "control": {
            "assignment_count": 1000,
            "records_received": 1000,
            "eligible_count": 1000,
            "success_count": 100,
        },
        "treatment": {
            "assignment_count": 1000,
            "records_received": 1000,
            "eligible_count": 1000,
            "success_count": 150,
        },
        "config": {"mde_value": 0.02},
    }
    client = TestClient(app)
    json_response = client.post("/api/v1/reports/json", json=payload)
    assert json_response.status_code == 200
    assert json_response.headers["content-type"].startswith("application/json")
    assert "attachment;" in json_response.headers["content-disposition"]
    assert json_response.json()["dataset_hash"]["algorithm"] == "SHA-256"

    html_response = client.post("/api/v1/reports/html", json=payload)
    assert html_response.status_code == 200
    assert html_response.headers["content-type"].startswith("text/html")
    assert "attachment;" not in html_response.headers["content-disposition"]
    assert "ExperimentLens Analysis Report" in html_response.text
    assert "Reproducibility metadata" in html_response.text
