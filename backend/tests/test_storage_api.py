from dataclasses import replace

from fastapi.testclient import TestClient

from experimentlens import api
from experimentlens.storage import ExperimentStore

client = TestClient(api.app)


def _payload(exp_id="history-exp", track_peeks=False):
    return {
        "experiment_id": exp_id,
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
        "config": {
            "mde_value": 0.02,
            "track_peeks_from_history": track_peeks,
        },
    }


def test_history_persists_runs_serves_saved_reports_and_tracks_peeks(monkeypatch):
    isolated = ExperimentStore(":memory:")
    monkeypatch.setattr(api, "store", isolated)

    first = client.post("/api/v1/analyses", json=_payload("peek-demo"))
    assert first.status_code == 200
    body1 = first.json()
    run_id = body1["run_id"]
    assert body1["look_number"] == 1
    assert body1["prior_looks"] == 0

    # Saved JSON and HTML reports should download without recalculating
    json_rep = client.get(f"/api/v1/reports/{run_id}/json")
    assert json_rep.status_code == 200
    assert json_rep.headers["Content-Disposition"].startswith("attachment;")
    html_rep = client.get(f"/api/v1/reports/{run_id}/html")
    assert html_rep.status_code == 200
    assert "style-src 'unsafe-inline'" in html_rep.headers["Content-Security-Policy"]

    # Second look with strict peek tracking enabled blocks confirmatory analysis
    second = client.post("/api/v1/analyses", json=_payload("peek-demo", track_peeks=True))
    assert second.status_code == 200
    body2 = second.json()
    assert body2["look_number"] == 2
    assert body2["prior_looks"] == 1
    assert body2["analysis"]["analysis_status"] == "blocked"
    codes = {f["code"] for f in body2["analysis"]["audit_findings"]}
    assert "unauthorized_interim_look" in codes

    # List and delete history
    history = client.get("/api/v1/history?experiment_id=peek-demo").json()
    assert history["count"] == 2
    deleted = client.delete(f"/api/v1/history/{run_id}")
    assert deleted.status_code == 200
    assert client.get(f"/api/v1/history/{run_id}").status_code == 404


def test_optional_api_key_auth_protects_api_v1_routes(monkeypatch):
    monkeypatch.setattr(
        api,
        "runtime_config",
        replace(api.runtime_config, api_key="secret-token-123"),
    )
    monkeypatch.setattr(api, "store", ExperimentStore(":memory:"))

    # Health endpoint stays public
    assert client.get("/health").status_code == 200

    # Protected endpoint rejects missing or wrong key
    assert client.get("/api/v1/history").status_code == 401
    assert client.get("/api/v1/history", headers={"X-API-Key": "wrong"}).status_code == 401

    # Valid key succeeds
    ok = client.get("/api/v1/history", headers={"X-API-Key": "secret-token-123"})
    assert ok.status_code == 200
