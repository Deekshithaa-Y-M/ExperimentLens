from fastapi.testclient import TestClient

from experimentlens.api import app

client = TestClient(app)


VALID_CSV = """user_id,group,converted,timestamp,revenue
u1,control,0,2026-01-01T00:00:00Z,0
u2,control,1,2026-01-01T01:00:00Z,49.99
u3,treatment,1,2026-01-01T00:30:00Z,79.50
u4,treatment,0,2026-01-01T02:00:00Z,0
"""


def test_csv_ingestion_auto_detects_window_and_returns_arm_counts():
    response = client.post(
        "/api/v1/ingestion/csv",
        json={"csv_content": VALID_CSV},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["has_blocking_issues"] is False
    assert body["window_auto_detected"] is True
    assert "revenue" in body["detected_columns"]
    assert body["control"] == {
        "assignment_count": 2,
        "records_received": 2,
        "eligible_count": 2,
        "success_count": 1,
        "missing_count": 0,
        "invalid_count": 0,
        "excluded_count": 0,
        "duplicate_count": 0,
        "valid_count": 2,
    }
    assert body["treatment"]["success_count"] == 1
    assert body["treatment"]["eligible_count"] == 2
    assert body["cross_group_count"] == 0
    assert body["summary"]["total_raw_rows"] == 4
    assert body["summary"]["rows_retained"] == 4
    assert len(body["preview"]["rows"]) == 4

    # Returned counts must flow cleanly into /api/v1/analyses
    analysis_response = client.post(
        "/api/v1/analyses",
        json={
            "experiment_id": "csv-roundtrip",
            "control": body["control"],
            "treatment": body["treatment"],
            "config": {"cross_group_count": body["cross_group_count"]},
        },
    )
    assert analysis_response.status_code == 200
    assert analysis_response.json()["analysis"]["control_rate"] == 0.5


def test_csv_ingestion_detects_duplicates_and_cross_group_users():
    dirty_csv = """user_id,group,converted,timestamp
u1,control,1,2026-01-01T00:00:00Z
u1,control,0,2026-01-01T01:00:00Z
u2,control,0,2026-01-01T00:00:00Z
u2,treatment,1,2026-01-01T00:30:00Z
u3,treatment,1,2026-01-01T01:00:00Z
"""
    response = client.post("/api/v1/ingestion/csv", json={"csv_content": dirty_csv})
    assert response.status_code == 200
    body = response.json()
    assert body["has_blocking_issues"] is True
    assert body["cross_group_count"] == 1
    assert body["summary"]["duplicate_user_count"] == 1
    issue_codes = {issue["code"] for issue in body["issues"]}
    assert "duplicate_user" in issue_codes
    assert "cross_group_user" in issue_codes


def test_csv_ingestion_rejects_partial_window_and_missing_columns():
    partial = client.post(
        "/api/v1/ingestion/csv",
        json={
            "csv_content": VALID_CSV,
            "experiment_start": "2026-01-01T00:00:00Z",
        },
    )
    assert partial.status_code == 422
    assert partial.json()["error"]["code"] == "invalid_csv_input"

    missing_cols = client.post(
        "/api/v1/ingestion/csv",
        json={"csv_content": "id,variant\n1,control\n"},
    )
    assert missing_cols.status_code == 422
    assert "missing required columns" in missing_cols.json()["error"]["message"]
