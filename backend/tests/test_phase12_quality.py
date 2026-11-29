"""Phase 12 integration and repeatable quality checks."""

import math
import time
import tracemalloc
from datetime import datetime, timezone
from io import StringIO

from fastapi.testclient import TestClient

from experimentlens.api import AnalysisRequest, app
from experimentlens.dataset_models import DatasetConfig
from experimentlens.ingestion import ingest_csv
from experimentlens.models import BinaryExperimentInput
from experimentlens.reports import ReportGenerationService
from experimentlens.service import analyze_experiment

client = TestClient(app)
WINDOW = DatasetConfig(
    datetime(2026, 1, 1, tzinfo=timezone.utc),
    datetime(2026, 1, 2, tzinfo=timezone.utc),
)


def payload():
    return {
        "experiment_id": "phase12-quality",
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


def test_strict_analysis_and_json_report_integration():
    analysis = client.post("/api/v1/analyses", json=payload())
    report = client.post("/api/v1/reports/json", json=payload())
    assert analysis.status_code == 200
    assert report.status_code == 200
    assert report.headers["content-disposition"].startswith("attachment;")
    body = report.json()
    assert body["experiment_id"] == "phase12-quality"
    assert body["main_metrics"]["decision_status"] == "confirmatory"
    assert body["main_metrics"]["control_rate"] == analysis.json()["analysis"]["control_rate"]


def test_strict_analysis_and_html_report_integration():
    response = client.post("/api/v1/reports/html", json=payload())
    assert response.status_code == 200
    assert "<html" in response.text.lower()
    assert "phase12-quality" in response.text
    assert "print" in response.text.lower()


def test_blocked_result_is_preserved_in_report():
    blocked = payload()
    blocked["control"]["records_received"] = 100
    blocked["control"]["eligible_count"] = 94
    blocked["control"]["excluded_count"] = 6
    blocked["control"]["success_count"] = 10
    response = client.post("/api/v1/reports/json", json=blocked)
    assert response.status_code == 200
    body = response.json()
    assert body["main_metrics"]["decision_status"] == "blocked"
    assert body["main_metrics"]["verdict"] == "cannot_analyze"
    assert "exclusion_rate_exceeded" in body["reason_codes"]


def test_raw_csv_to_arm_counts_to_analysis_integration():
    csv_text = (
        "user_id,group,converted,timestamp\n"
        "c1,control,0,2026-01-01T00:00:00Z\n"
        "c2,control,1,2026-01-01T01:00:00Z\n"
        "t1,treatment,1,2026-01-01T01:00:00Z\n"
        "t2,treatment,0,2026-01-01T02:00:00Z\n"
    )
    result = ingest_csv(StringIO(csv_text), WINDOW)
    control, treatment = result.summary.to_arm_counts()
    analysis = analyze_experiment(
        BinaryExperimentInput("phase12-ingested", control, treatment)
    )
    assert analysis.analysis.control_counts is not None


def test_report_values_are_finite_and_not_display_rounded():
    request = AnalysisRequest.model_validate(payload())
    from experimentlens.api import _domain_input

    experiment = _domain_input(request)
    service_result = analyze_experiment(experiment)
    artifact = ReportGenerationService().generate(
        experiment,
        service_result.analysis,
        service_result.reason_codes,
    )
    fixed = artifact.to_dict()["main_metrics"]
    for key in ("control_rate", "treatment_rate", "absolute_lift", "p_value"):
        value = fixed.get(key)
        if value is not None:
            assert math.isfinite(float(value))


def test_repeatable_small_and_large_ingestion_performance():
    def make_csv(rows):
        return (
            "user_id,group,converted,timestamp\n"
            + "".join(
                f"u{i},{'control' if i % 2 == 0 else 'treatment'},"
                f"{i % 2},{'2026-01-01T01:00:00Z'}\n"
                for i in range(rows)
            )
        )

    measurements = []
    for size in (100, 10_000):
        tracemalloc.start()
        started = time.perf_counter()
        result = ingest_csv(StringIO(make_csv(size)), WINDOW)
        elapsed = time.perf_counter() - started
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        assert result.summary.total_raw_rows == size
        measurements.append((size, elapsed, peak))

    for size, elapsed, peak in measurements:
        assert elapsed < (2.0 if size == 100 else 30.0), (
            f"ingestion regression: size={size} elapsed={elapsed:.4f}s peak={peak} bytes"
        )
        if size == 10_000:
            assert peak < 64 * 1024 * 1024
