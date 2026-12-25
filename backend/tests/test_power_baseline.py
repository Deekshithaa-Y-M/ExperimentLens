from fastapi.testclient import TestClient

from experimentlens.api import app

client = TestClient(app)


def test_zero_control_rate_reports_clear_power_error_and_recovers_with_planned_baseline():
    payload = {
        "experiment_id": "zero-baseline",
        "control": {
            "assignment_count": 500,
            "records_received": 500,
            "eligible_count": 500,
            "success_count": 0,
        },
        "treatment": {
            "assignment_count": 500,
            "records_received": 500,
            "eligible_count": 500,
            "success_count": 10,
        },
        "config": {"mde_value": 0.02},
    }
    without_planned = client.post("/api/v1/analyses", json=payload)
    assert without_planned.status_code == 200
    body = without_planned.json()["analysis"]
    assert body["design_status"] == "unavailable"
    finding = next(f for f in body["audit_findings"] if f["code"] == "power_planning_unavailable")
    assert "planned baseline rate" in finding["evidence"]
    assert "0.0000%" in finding["evidence"]

    payload["config"]["planned_baseline_rate"] = 0.05
    with_planned = client.post("/api/v1/analyses", json=payload)
    assert with_planned.status_code == 200
    planned_body = with_planned.json()["analysis"]
    assert planned_body["design_status"] in {"adequately_powered", "underpowered"}
    assert planned_body["planning_metadata"]["baseline_source"] == "planned_baseline_rate"
    assert planned_body["planning_metadata"]["baseline_rate"] == 0.05
