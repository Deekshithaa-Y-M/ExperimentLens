import asyncio
import json
import logging

from fastapi.testclient import TestClient

from experimentlens import api
from experimentlens.api import RequestSizeLimitMiddleware, app

client = TestClient(app)


class _DummyAsgiApp:
    def __init__(self):
        self.called = False

    async def __call__(self, scope, receive, send):
        self.called = True
        message = await receive()
        assert message["type"] == "http.request"
        await send({"type": "http.response.start", "status": 204, "headers": []})
        await send({"type": "http.response.body", "body": b"", "more_body": False})


def _run_request_middleware(body, limit, include_content_length=True):
    async def run():
        messages = [
            {"type": "http.request", "body": body, "more_body": False}
        ]
        received = iter(messages)

        async def receive():
            return next(received)

        sent = []

        async def send(message):
            sent.append(message)

        headers = [(b"content-length", str(len(body)).encode())] if include_content_length else []
        scope = {"type": "http", "method": "POST", "headers": headers}
        dummy = _DummyAsgiApp()
        middleware = RequestSizeLimitMiddleware(dummy, limit)
        await middleware(scope, receive, send)
        return dummy.called, sent

    return asyncio.run(run())


def test_request_size_middleware_accepts_below_and_exact_limits_without_content_length():
    called, sent = _run_request_middleware(b"x" * 9, 10, include_content_length=False)
    assert called is True
    assert sent[0]["status"] == 204
    called, sent = _run_request_middleware(b"x" * 10, 10, include_content_length=False)
    assert called is True
    assert sent[0]["status"] == 204


def test_request_size_middleware_rejects_above_limit_without_analysis():
    called, sent = _run_request_middleware(b"x" * 11, 10, include_content_length=False)
    assert called is False
    assert sent[0]["status"] == 413
    assert json.loads(sent[1]["body"])["error"]["code"] == "request_too_large"


def test_request_size_middleware_checks_projected_size_before_buffering(monkeypatch):
    appended_chunks = []

    class _TrackingBuffer:
        def __init__(self):
            self.value = b""

        def __len__(self):
            return len(self.value)

        def extend(self, chunk):
            appended_chunks.append(chunk)
            self.value += chunk

        def __bytes__(self):
            return self.value

    monkeypatch.setattr(api, "bytearray", _TrackingBuffer, raising=False)
    called, sent = _run_request_middleware(b"x" * 11, 10, include_content_length=False)
    assert called is False
    assert sent[0]["status"] == 413
    assert appended_chunks == []


def request_payload(**overrides):
    payload = {
        "experiment_id": "api-example",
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
    payload.update(overrides)
    return payload


def test_health_and_valid_analysis_response():
    assert client.get("/health").json() == {"status": "ok"}
    response = client.post("/api/v1/analyses", json=request_payload())
    assert response.status_code == 200
    body = response.json()
    assert body["experiment_id"] == "api-example"
    assert body["analysis"]["analysis_status"] == "confirmatory"
    assert body["analysis"]["control_rate"] == 0.1
    assert body["analysis"]["treatment_rate"] == 0.15
    assert "method_two_proportion_z" in body["reason_codes"]
    assert body["analysis"]["reliability_audit"]["overall_reliability"] == "review_recommended"
    assert body["analysis"]["audit_reason_codes"] == ["underpowered"]
    assert "why_this_conclusion" in body["analysis"]["explanation"]
    assert "not the probability that a hypothesis is true" in (
        body["analysis"]["explanation"]["statistical_significance"]
    )


def test_exploratory_analysis_has_no_confirmatory_verdict():
    response = client.post(
        "/api/v1/analyses",
        json=request_payload(config={"mode": "exploratory"}),
    )
    assert response.status_code == 200
    body = response.json()["analysis"]
    assert body["analysis_status"] == "exploratory"
    assert body["verdict"] is None


def test_blocked_quality_gate_has_structured_reason_codes():
    payload = request_payload()
    payload["control"]["records_received"] = 100
    payload["control"]["eligible_count"] = 94
    payload["control"]["success_count"] = 10
    payload["control"]["excluded_count"] = 6
    response = client.post("/api/v1/analyses", json=payload)
    assert response.status_code == 200
    body = response.json()
    assert body["analysis"]["analysis_status"] == "blocked"
    assert body["analysis"]["verdict"] == "cannot_analyze"
    assert "exclusion_rate_exceeded" in body["reason_codes"]
    assert "data_quality_blocked" in body["reason_codes"]


def test_invalid_requests_are_structured_and_do_not_run_analysis():
    payload = request_payload()
    payload["control"]["success_count"] = 1.5
    response = client.post("/api/v1/analyses", json=payload)
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "invalid_analysis_request"
    assert error["details"]


def test_domain_constraints_are_structured():
    payload = request_payload()
    payload["control"]["success_count"] = 1001
    response = client.post("/api/v1/analyses", json=payload)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_analysis_request"


def test_invalid_mode_and_relative_mde_are_rejected():
    for config in ({"mode": "invalid"}, {"mde_type": "relative"}):
        response = client.post(
            "/api/v1/analyses",
            json=request_payload(config=config),
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "invalid_analysis_request"


def test_api_exposes_multiple_testing_and_stopping_audit():
    response = client.post(
        "/api/v1/analyses",
        json=request_payload(config={
            "hypothesis_count": 2,
            "primary_hypothesis_count": 2,
            "interim_looks": 1,
        }),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["analysis"]["analysis_status"] == "blocked"
    assert set(body["analysis"]["audit_reason_codes"]) >= {
        "multiple_primary_hypotheses",
        "unauthorized_interim_look",
    }
    assert body["analysis"]["reliability_audit"]["blocking"] is True


def test_api_exploratory_audit_is_review_recommended():
    response = client.post(
        "/api/v1/analyses",
        json=request_payload(config={
            "mode": "exploratory",
            "hypothesis_count": 2,
            "interim_looks": 1,
            "cross_group_count": 1,
        }),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["analysis"]["analysis_status"] == "exploratory"
    assert body["analysis"]["reliability"] == "review_recommended"
    assert body["analysis"]["verdict"] is None


def test_deterministic_full_precision_response():
    payload = request_payload()
    first = client.post("/api/v1/analyses", json=payload)
    second = client.post("/api/v1/analyses", json=payload)
    body1 = first.json()
    body2 = second.json()
    assert body1["experiment_id"] == body2["experiment_id"]
    assert body1["analysis"] == body2["analysis"]
    assert body1["reason_codes"] == body2["reason_codes"]
    assert body1["run_id"] != body2["run_id"]
    assert body2["look_number"] == body1["look_number"] + 1
    assert body1["analysis"]["p_value"] < 0.001


def test_invalid_boundary_shapes_are_rejected_without_analysis():
    payload = request_payload()
    payload["unexpected"] = True
    response = client.post("/api/v1/analyses", json=payload)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_analysis_request"

    response = client.post("/api/v1/analyses", content="{malformed")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_analysis_request"

    payload = request_payload()
    payload["control"]["success_count"] = None
    response = client.post("/api/v1/analyses", json=payload)
    assert response.status_code == 422

    payload = request_payload()
    payload["control"]["assignment_count"] = -1
    response = client.post("/api/v1/analyses", json=payload)
    assert response.status_code == 422


def test_non_finite_configuration_is_rejected():
    payload = json.dumps(request_payload(config={"mde_value": float("inf")}))
    response = client.post(
        "/api/v1/analyses",
        content=payload,
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_analysis_request"


def test_blocked_and_sparse_results_remain_explicit():
    blocked = request_payload()
    blocked["treatment"]["assignment_count"] = 10
    blocked["treatment"]["records_received"] = 10
    blocked["treatment"]["eligible_count"] = 10
    blocked["treatment"]["success_count"] = 1
    response = client.post("/api/v1/analyses", json=blocked)
    assert response.status_code == 200
    assert response.json()["analysis"]["analysis_status"] == "blocked"
    assert response.json()["analysis"]["verdict"] == "cannot_analyze"

    sparse = request_payload()
    for arm in (sparse["control"], sparse["treatment"]):
        arm.update(
            assignment_count=4,
            records_received=4,
            eligible_count=4,
            success_count=0,
        )
    response = client.post("/api/v1/analyses", json=sparse)
    assert response.status_code == 200
    assert response.json()["analysis"]["selected_method"] == "fisher_exact"


def test_large_valid_counts_remain_serializable():
    payload = request_payload()
    for arm, success_count in ((payload["control"], 100_000_000), (payload["treatment"], 120_000_000)):
        arm.update(
            assignment_count=1_000_000_000,
            records_received=1_000_000_000,
            eligible_count=1_000_000_000,
            success_count=success_count,
        )
    response = client.post("/api/v1/analyses", json=payload)
    assert response.status_code == 200
    assert response.json()["analysis"]["control_rate"] == 0.1
    assert response.json()["analysis"]["treatment_rate"] == 0.12


def test_boundary_logging_uses_request_id_without_payload(caplog):
    caplog.set_level(logging.INFO, logger="experimentlens.api")
    response = client.post(
        "/api/v1/analyses",
        headers={"X-Request-ID": "phase6-test"},
        json=request_payload(),
    )
    assert response.status_code == 200
    messages = [record.message for record in caplog.records]
    assert "request_started" in messages
    assert "request_completed" in messages
    assert all(record.request_id == "phase6-test" for record in caplog.records)
    assert all("api-example" not in record.getMessage() for record in caplog.records)


def test_unexpected_errors_return_safe_error_response(monkeypatch):
    def fail(_experiment):
        raise RuntimeError("internal detail that must not be exposed")

    monkeypatch.setattr(api, "analyze_experiment", fail)
    isolated_client = TestClient(app, raise_server_exceptions=False)
    response = isolated_client.post("/api/v1/analyses", json=request_payload())
    assert response.status_code == 500
    assert response.json() == {
        "error": {
            "code": "internal_analysis_error",
            "message": "The analysis could not be completed.",
        }
    }
    assert "internal detail" not in response.text


def test_request_body_limit_boundaries_return_only_413_above_limit():
    limit = api.runtime_config.max_request_bytes
    below = client.post(
        "/api/v1/analyses",
        content=b"x" * (limit - 1),
        headers={"Content-Type": "application/json"},
    )
    exactly = client.post(
        "/api/v1/analyses",
        content=b"x" * limit,
        headers={"Content-Type": "application/json"},
    )
    above = client.post(
        "/api/v1/analyses",
        content=b"x" * (limit + 1),
        headers={"Content-Type": "application/json"},
    )
    assert below.status_code != 413
    assert exactly.status_code != 413
    assert above.status_code == 413
    assert above.json()["error"]["code"] == "request_too_large"


def test_security_headers_are_applied_and_no_payload_is_logged(caplog):
    response = client.post("/api/v1/analyses", json=request_payload())
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert "api-example" not in "\n".join(
        record.getMessage() for record in caplog.records
    )


def test_docs_csp_allows_only_required_swagger_assets_without_weakening_api_policy():
    docs_response = client.get("/docs")
    docs_csp = docs_response.headers["Content-Security-Policy"]
    assert docs_response.status_code == 200
    assert "https://cdn.jsdelivr.net" in docs_csp
    assert "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net" in docs_csp
    assert "frame-ancestors 'none'" in docs_csp

    api_response = client.get("/health")
    assert api_response.headers["Content-Security-Policy"] == (
        "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"
    )


def test_html_report_csp_allows_its_inline_print_styles_only():
    response = client.post("/api/v1/reports/html", json=request_payload())
    csp = response.headers["Content-Security-Policy"]
    assert response.status_code == 200
    assert "style-src 'unsafe-inline'" in csp
    assert "script-src" not in csp
    assert "frame-ancestors 'none'" in csp
