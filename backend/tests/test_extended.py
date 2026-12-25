from fastapi.testclient import TestClient

from experimentlens.api import app
from experimentlens.extended import adjust_p_values

client = TestClient(app)


def test_continuous_analysis_matches_expected_welch_result():
    response = client.post(
        "/api/v1/analyses/continuous",
        json={
            "experiment_id": "rev-test",
            "metric_name": "revenue_per_user",
            "control": {"name": "control", "count": 500, "mean": 10.0, "std_dev": 5.0},
            "treatment": {"name": "treatment", "count": 500, "mean": 12.0, "std_dev": 6.0},
            "mde_value": 1.0,
            "metric_direction": "higher",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["selected_method"] == "welch_t_test"
    assert body["absolute_difference"] == 2.0
    assert body["p_value"] < 0.001
    assert body["verdict"] == "positive_result"
    assert body["difference_interval"]["lower"] > 1.0


def test_continuous_csv_analysis_extracts_revenue_column():
    csv_data = """user_id,group,converted,timestamp,revenue
u1,control,0,2026-01-01T00:00:00Z,0
u2,control,1,2026-01-01T01:00:00Z,10
u3,control,1,2026-01-01T02:00:00Z,12
u4,treatment,1,2026-01-01T00:00:00Z,25
u5,treatment,1,2026-01-01T01:00:00Z,30
u6,treatment,1,2026-01-01T02:00:00Z,28
u7,treatment,0,2026-01-01T03:00:00Z,bad-value
"""
    response = client.post(
        "/api/v1/analyses/continuous/csv",
        json={"experiment_id": "rev-csv", "csv_content": csv_data, "value_column": "revenue"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["skipped_rows"] == 1
    assert body["control"]["count"] == 3
    assert body["treatment"]["count"] == 3
    assert body["treatment"]["mean"] > body["control"]["mean"]
    assert body["p_value"] < 0.05


def test_adjust_p_values_holm_bonferroni_bh():
    raw = [0.01, 0.04, 0.03]
    holm = adjust_p_values(raw, "holm")
    assert round(holm[0], 4) == 0.03
    assert round(holm[2], 4) == 0.06
    assert round(holm[1], 4) == 0.06

    bonf = adjust_p_values(raw, "bonferroni")
    assert [round(x, 4) for x in bonf] == [0.03, 0.12, 0.09]

    bh = adjust_p_values(raw, "bh")
    assert round(bh[0], 4) == 0.03
    assert round(bh[1], 4) == 0.04


def test_multi_arm_binary_analysis_applies_correction():
    response = client.post(
        "/api/v1/analyses/multi-arm",
        json={
            "experiment_id": "abc-test",
            "control": {"name": "control", "eligible_count": 1000, "success_count": 100},
            "variants": [
                {"name": "variant_b", "eligible_count": 1000, "success_count": 105},
                {"name": "variant_c", "eligible_count": 1000, "success_count": 160},
            ],
            "correction": "holm",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["omnibus_test"]["significant"] is True
    assert "variant_c" in body["winning_variants"]
    assert "variant_b" not in body["winning_variants"]


def test_guardrail_evaluation_detects_latency_regression():
    response = client.post(
        "/api/v1/analyses/guardrails",
        json={
            "guardrails": [
                {
                    "name": "page_load_ms",
                    "metric_type": "continuous",
                    "direction": "lower",
                    "max_regression": 20,
                    "control": {"count": 500, "mean": 200.0, "std_dev": 30.0},
                    "treatment": {"count": 500, "mean": 250.0, "std_dev": 35.0},
                },
                {
                    "name": "error_rate",
                    "metric_type": "binary",
                    "direction": "lower",
                    "control": {"eligible_count": 1000, "success_count": 10},
                    "treatment": {"eligible_count": 1000, "success_count": 10},
                },
            ]
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["overall_status"] == "failed"
    statuses = {item["name"]: item["status"] for item in body["guardrails"]}
    assert statuses["page_load_ms"] == "failed"
    assert statuses["error_rate"] == "passed"
