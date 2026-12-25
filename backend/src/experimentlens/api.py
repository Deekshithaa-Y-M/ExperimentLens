"""Versioned FastAPI boundary for the ExperimentLens statistical service."""

import csv
import hmac
import io
import json
import logging
import math
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Literal, cast
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import __version__
from .compat import StrEnum
from .config import load_runtime_config
from .dataset_models import DatasetConfig, DatasetIssue, DatasetSchema
from .dataset_validation import parse_timestamp
from .errors import ValidationError
from .extended import (
    BinaryArmSimple,
    ContinuousArmSummary,
    CorrectionMethod,
    analyze_continuous,
    analyze_multi_arm_binary,
    evaluate_guardrails,
    extract_continuous_from_csv,
)
from .ingestion import ingest_csv
from .ingestion_errors import SchemaError, UnreadableInputError
from .models import (
    AnalysisConfig,
    ArmCounts,
    BinaryExperimentInput,
    Direction,
    Interval,
    PreRegistrationStatus,
    Warning,
)
from .monitoring import metrics
from .reliability import (
    AuditCategory,
    AuditSeverity,
    MultipleTestingContext,
    ReliabilityAuditContext,
    StoppingContext,
)
from .reports import ReportArtifact, ReportGenerationService, safe_report_filename
from .service import analyze_experiment
from .storage import ExperimentStore

logger = logging.getLogger("experimentlens.api")


class AnalysisMode(StrEnum):
    CONFIRMATORY = "confirmatory"
    EXPLORATORY = "exploratory"


class ArmRequest(BaseModel):
    """Strict request representation of one experiment arm."""

    model_config = ConfigDict(extra="forbid")

    assignment_count: StrictInt = Field(ge=0)
    records_received: StrictInt = Field(ge=0)
    eligible_count: StrictInt = Field(ge=0)
    success_count: StrictInt = Field(ge=0)
    missing_count: StrictInt = Field(default=0, ge=0)
    invalid_count: StrictInt = Field(default=0, ge=0)
    excluded_count: StrictInt = Field(default=0, ge=0)
    duplicate_count: StrictInt = Field(default=0, ge=0)
    valid_count: StrictInt | None = Field(default=None, ge=0)


class ConfigRequest(BaseModel):
    """Strict request representation of the pre-registered analysis plan."""

    model_config = ConfigDict(extra="forbid")

    mode: AnalysisMode = AnalysisMode.CONFIRMATORY
    alpha: float = Field(default=0.05, gt=0, lt=1)
    confidence_level: float = Field(default=0.95, gt=0, lt=1)
    target_power: float = Field(default=0.80, gt=0, lt=1)
    expected_treatment_share: float = Field(default=0.50, gt=0, lt=1)
    mde_type: Literal["absolute"] = "absolute"
    mde_value: float = Field(default=0.05, gt=0)
    metric_direction: Direction = Direction.HIGHER
    mde_direction: Direction = Direction.EITHER
    exclusion_tolerance: float = Field(default=0.05, ge=0, lt=1)
    missingness_difference_tolerance: float = Field(default=0.05, ge=0, lt=1)
    srm_warning_threshold: float = Field(default=0.05, ge=0, lt=1)
    srm_blocking_p_value: float = Field(default=0.001, ge=0, lt=1)
    pre_registered: bool | None = None
    hypothesis_count: StrictInt = Field(default=1, gt=0)
    primary_hypothesis_count: StrictInt = Field(default=1, gt=0)
    primary_metric_prespecified: bool = True
    multiplicity_adjustment_applied: bool = False
    multiplicity_adjustment_method: str | None = None
    registered_stopping_rule: str = "fixed"
    interim_looks: StrictInt = Field(default=0, ge=0)
    analysis_before_end_condition: bool = False
    optional_stopping_declared: bool = False
    registered_before_outcome_inspection: bool = True
    cross_group_count: StrictInt = Field(default=0, ge=0)
    planned_baseline_rate: float | None = Field(default=None, gt=0, lt=1)
    track_peeks_from_history: bool = False

    @model_validator(mode="after")
    def validate_finite_values(self) -> "ConfigRequest":
        for name in (
            "alpha",
            "confidence_level",
            "target_power",
            "expected_treatment_share",
            "mde_value",
            "exclusion_tolerance",
            "missingness_difference_tolerance",
            "srm_warning_threshold",
            "srm_blocking_p_value",
        ):
            if not math.isfinite(getattr(self, name)):
                raise ValueError(f"{name} must be finite")
        if self.planned_baseline_rate is not None and not math.isfinite(self.planned_baseline_rate):
            raise ValueError("planned_baseline_rate must be finite")
        return self


class AnalysisRequest(BaseModel):
    """JSON request contract for ``POST /api/v1/analyses``."""

    model_config = ConfigDict(extra="forbid")

    experiment_id: str = Field(min_length=1)
    control: ArmRequest
    treatment: ArmRequest
    config: ConfigRequest = Field(default_factory=ConfigRequest)

    @model_validator(mode="after")
    def validate_experiment_id(self) -> "AnalysisRequest":
        if not self.experiment_id.strip():
            raise ValueError("experiment_id is required")
        return self


class AnalysisPayload(BaseModel):
    """Typed representation of the full-precision domain result."""

    model_config = ConfigDict(extra="forbid")

    experiment_id: str
    metric_name: str
    metric_type: str
    metric_unit: str
    metric_direction: Direction
    mde_direction: Direction
    primary_or_secondary: str
    mde_type: str
    absolute_mde: float | None
    mde_value: float | None
    control_label: str
    treatment_label: str
    randomization_unit: str
    specification_version: str
    selected_method: str | None
    method_selection_reason: str | None
    control_counts: ArmCounts | None
    treatment_counts: ArmCounts | None
    expected_treatment_share: float | None
    observed_treatment_share: float | None
    allocation_deviation: float | None
    srm_statistic: float | None
    srm_p_value: float | None
    control_rate: float | None
    treatment_rate: float | None
    absolute_lift: float | None
    relative_lift: float | None
    control_interval: Interval | None
    treatment_interval: Interval | None
    difference_interval: Interval | None
    test_statistic: float | None
    degrees_of_freedom: int | None
    p_value: float | None
    alpha: float | None
    confidence_level: float | None
    planned_power: float | None
    required_control_sample_size: int | None
    required_treatment_sample_size: int | None
    design_status: str
    evidence_status: str
    analysis_status: str
    reliability: str
    verdict: str | None
    warnings: list[Warning]
    exclusion_rates: dict[str, float | None]
    records_received: dict[str, int]
    eligible_counts: dict[str, int]
    valid_counts: dict[str, int]
    excluded_counts: dict[str, int]
    missing_counts: dict[str, int]
    invalid_counts: dict[str, int]
    duplicate_counts: dict[str, int]
    exclusion_reasons: dict[str, dict[str, int]]
    pre_registration_status: str | None
    stopping_rule_status: str | None
    reasons: list[str]
    planning_method: str | None
    planning_metadata: dict[str, Any]
    reproducibility: dict[str, Any]
    reliability_audit: "ReliabilityAuditPayload | None"
    audit_findings: list["AuditFindingPayload"]
    audit_reason_codes: list[str]
    explanation: dict[str, Any]


class AuditFindingPayload(BaseModel):
    code: str
    category: AuditCategory
    severity: AuditSeverity
    message: str
    evidence: str
    remediation: str
    blocking: bool


class ReliabilityAuditPayload(BaseModel):
    findings: list[AuditFindingPayload]
    overall_reliability: str
    blocking: bool
    review_recommended: bool
    categories_checked: list[AuditCategory]
    summary: str
    metadata: dict[str, Any]
    reason_codes: list[str]


AnalysisPayload.model_rebuild()


class AnalysisResponse(BaseModel):
    """Stable response envelope with full-precision analysis data."""

    model_config = ConfigDict(extra="allow")

    experiment_id: str
    analysis: AnalysisPayload
    reason_codes: list[str]
    run_id: str | None = None
    look_number: int | None = None
    prior_looks: int | None = None
    created_at: str | None = None


class ErrorDetail(BaseModel):
    location: list[str | int]
    message: str
    type: str


class ErrorResponse(BaseModel):
    error: dict[str, Any]


class CsvIngestionRequest(BaseModel):
    """JSON request contract for ``POST /api/v1/ingestion/csv``."""

    model_config = ConfigDict(extra="forbid")

    csv_content: str = Field(min_length=1)
    experiment_start: str | None = None
    experiment_end: str | None = None
    expected_treatment_share: float = Field(default=0.50, gt=0, lt=1)
    user_id_column: str = Field(default="user_id", min_length=1)
    group_column: str = Field(default="group", min_length=1)
    conversion_column: str = Field(default="converted", min_length=1)
    timestamp_column: str = Field(default="timestamp", min_length=1)
    preview_limit: StrictInt = Field(default=10, ge=0, le=50)

    @model_validator(mode="after")
    def validate_csv_request(self) -> "CsvIngestionRequest":
        if not math.isfinite(self.expected_treatment_share):
            raise ValueError("expected_treatment_share must be finite")
        for col_name in (
            "user_id_column",
            "group_column",
            "conversion_column",
            "timestamp_column",
        ):
            if not getattr(self, col_name).strip():
                raise ValueError(f"{col_name} must not be blank")
        return self


class CsvIssuePayload(BaseModel):
    code: str
    severity: str
    row_numbers: list[int]
    row_identifiers: list[str]
    affected_column: str | None
    message: str
    evidence: str
    remediation: str


class CsvIngestionResponse(BaseModel):
    """Validated summary, derived arm counts, issues, and preview for an uploaded CSV."""

    dataset_hash: str
    has_blocking_issues: bool
    window_auto_detected: bool
    experiment_start: str
    experiment_end: str
    detected_columns: list[str]
    control: ArmRequest
    treatment: ArmRequest
    cross_group_count: int
    summary: dict[str, Any]
    issues: list[CsvIssuePayload]
    preview: dict[str, Any]


def _arm(value: ArmRequest) -> ArmCounts:
    return ArmCounts(**value.model_dump())


def _domain_input(value: AnalysisRequest, *, prior_looks: int = 0) -> BinaryExperimentInput:
    config = value.config
    confirmatory = config.mode == AnalysisMode.CONFIRMATORY
    effective_interim_looks = (
        max(config.interim_looks, prior_looks)
        if config.track_peeks_from_history
        else config.interim_looks
    )
    return BinaryExperimentInput(
        experiment_id=value.experiment_id,
        control=_arm(value.control),
        treatment=_arm(value.treatment),
        config=AnalysisConfig(
            alpha=config.alpha,
            confidence_level=config.confidence_level,
            target_power=config.target_power,
            expected_treatment_share=config.expected_treatment_share,
            absolute_mde=config.mde_value,
            metric_direction=config.metric_direction,
            mde_direction=config.mde_direction,
            exclusion_tolerance=config.exclusion_tolerance,
            missingness_difference_tolerance=config.missingness_difference_tolerance,
            srm_warning_threshold=config.srm_warning_threshold,
            srm_blocking_p_value=config.srm_blocking_p_value,
            pre_registration_status=(
                PreRegistrationStatus.REGISTERED
                if confirmatory and config.pre_registered is not False
                else PreRegistrationStatus.NOT_REGISTERED
            ),
            planned_baseline_rate=config.planned_baseline_rate,
        ),
        audit_context=ReliabilityAuditContext(
            multiple_testing=MultipleTestingContext(
                hypothesis_count=config.hypothesis_count,
                primary_hypothesis_count=config.primary_hypothesis_count,
                primary_metric_prespecified=config.primary_metric_prespecified,
                adjustment_applied=config.multiplicity_adjustment_applied,
                adjustment_method=config.multiplicity_adjustment_method,
            ),
            stopping=StoppingContext(
                registered_stopping_rule=config.registered_stopping_rule,
                interim_looks=effective_interim_looks,
                analysis_before_end_condition=config.analysis_before_end_condition,
                optional_stopping_declared=config.optional_stopping_declared,
                registered_before_outcome_inspection=config.registered_before_outcome_inspection,
            ),
            cross_group_count=config.cross_group_count,
            confirmatory=confirmatory,
        ),
    )


def _finite(value: Any, path: str = "analysis") -> None:
    if isinstance(value, float) and not math.isfinite(value):
        raise RuntimeError(f"{path} contains a non-finite value")
    if isinstance(value, dict):
        for key, child in value.items():
            _finite(child, f"{path}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            _finite(child, f"{path}[{index}]")


app = FastAPI(title="ExperimentLens API", version=__version__)
runtime_config = load_runtime_config()
store = ExperimentStore(runtime_config.db_path)


class RequestSizeLimitMiddleware:
    """Reject oversized request bodies before JSON parsing or analysis."""

    def __init__(
        self,
        app: Any,
        max_request_bytes: int,
        path_limits: dict[str, int] | None = None,
    ) -> None:
        self.app = app
        self.max_request_bytes = max_request_bytes
        self.path_limits = path_limits or {}

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http" or scope["method"] not in {"POST", "PUT", "PATCH"}:
            await self.app(scope, receive, send)
            return
        limit = self.path_limits.get(scope.get("path", ""), self.max_request_bytes)
        headers = {key.lower(): value for key, value in scope.get("headers", [])}
        content_length = headers.get(b"content-length")
        if content_length:
            try:
                declared_length = int(content_length)
                if declared_length < 0 or declared_length > limit:
                    await JSONResponse(
                        status_code=413,
                        content={
                            "error": {
                                "code": "request_too_large",
                                "message": "Request body exceeds the configured size limit.",
                            }
                        },
                    )(scope, receive, send)
                    return
            except ValueError:
                pass

        body = bytearray()
        more_body = True
        while more_body:
            message = await receive()
            if message["type"] == "http.disconnect":
                break
            if message["type"] != "http.request":
                continue
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > limit:
                await JSONResponse(
                    status_code=413,
                    content={
                        "error": {
                            "code": "request_too_large",
                            "message": "Request body exceeds the configured size limit.",
                        }
                    },
                )(scope, receive, send)
                return
            body.extend(chunk)
            more_body = bool(message.get("more_body", False))

        replayed = False

        async def replay_receive() -> dict[str, Any]:
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return {"type": "http.disconnect"}

        await self.app(scope, replay_receive, send)


app.add_middleware(
    RequestSizeLimitMiddleware,
    max_request_bytes=runtime_config.max_request_bytes,
    path_limits={
        "/api/v1/ingestion/csv": max(
            runtime_config.max_request_bytes, runtime_config.max_csv_bytes
        ),
        "/api/v1/analyses/continuous/csv": max(
            runtime_config.max_request_bytes, runtime_config.max_csv_bytes
        ),
    },
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(runtime_config.allowed_hosts))
if runtime_config.allowed_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(runtime_config.allowed_origins),
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Content-Type", "X-Request-ID", "X-API-Key"],
        max_age=600,
    )


@app.middleware("http")
async def api_key_auth_middleware(request: Request, call_next: Any) -> JSONResponse:
    expected = runtime_config.api_key
    if expected and request.url.path.startswith("/api/v1/") and request.method != "OPTIONS":
        supplied = request.headers.get("x-api-key", "")
        if not hmac.compare_digest(supplied, expected):
            return JSONResponse(
                status_code=401,
                content={
                    "error": {
                        "code": "unauthorized",
                        "message": "A valid X-API-Key header is required.",
                    }
                },
            )
    return cast(JSONResponse, await call_next(request))


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next: Any) -> JSONResponse:
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path in {"/docs", "/docs/oauth2-redirect"}:
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; "
            "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
            "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
            "img-src 'self' data: https://fastapi.tiangolo.com; "
            "font-src 'self' data: https://cdn.jsdelivr.net; "
            "connect-src 'self'; "
            "frame-ancestors 'none'; base-uri 'none'"
        )
    elif request.url.path == "/api/v1/reports/html" or (
        request.url.path.startswith("/api/v1/reports/") and request.url.path.endswith("/html")
    ):
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; style-src 'unsafe-inline'; "
            "frame-ancestors 'none'; base-uri 'none'"
        )
    else:
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"
        )
    response.headers["Cache-Control"] = "no-store"
    return cast(JSONResponse, response)


def _request_id(request: Request) -> str:
    supplied = request.headers.get("x-request-id", "")
    if supplied and len(supplied) <= 64 and all(
        character.isalnum() or character in "._-" for character in supplied
    ):
        return supplied
    return uuid4().hex


@app.middleware("http")
async def observability_middleware(request: Request, call_next: Any) -> JSONResponse:
    request_id = _request_id(request)
    request.state.request_id = request_id
    started = time.perf_counter()
    logger.info(
        "request_started",
        extra={"request_id": request_id, "method": request.method, "path": request.url.path},
    )
    try:
        response = await call_next(request)
    except Exception:
        logger.error(
            "request_failed",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "duration_ms": round((time.perf_counter() - started) * 1000, 3),
                "error": "internal_error",
            },
        )
        metrics.record_request("internal_error", (time.perf_counter() - started) * 1000)
        raise
    outcome = "success" if response.status_code < 400 else "failure"
    metrics.record_request(outcome, (time.perf_counter() - started) * 1000)
    logger.info(
        "request_completed",
        extra={
            "request_id": request_id,
            "method": request.method,
            "path": request.url.path,
            "status_code": response.status_code,
            "duration_ms": round((time.perf_counter() - started) * 1000, 3),
        },
    )
    return cast(JSONResponse, response)


@app.exception_handler(RequestValidationError)
async def request_validation_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    metrics.record_request("invalid", 0.0)
    details = [
        {"location": [str(item) for item in error["loc"]], "message": error["msg"],
         "type": error["type"]}
        for error in exc.errors()
    ]
    logger.warning(
        "request_validation_failed",
        extra={"request_id": request.state.request_id, "detail_count": len(details)},
    )
    return JSONResponse(
        status_code=422,
        content={"error": {"code": "invalid_analysis_request", "message": "Request validation failed",
                            "details": details}},
    )


@app.exception_handler(ValidationError)
async def domain_validation_handler(request: Request, exc: ValidationError) -> JSONResponse:
    metrics.record_request("invalid", 0.0)
    logger.warning(
        "domain_validation_failed",
        extra={"request_id": request.state.request_id, "error": str(exc)},
    )
    return JSONResponse(
        status_code=422,
        content={"error": {"code": "invalid_analysis_request", "message": str(exc), "details": []}},
    )


@app.exception_handler(Exception)
async def internal_error_handler(request: Request, _exc: Exception) -> JSONResponse:
    logger.error(
        "internal_error",
        extra={"request_id": request.state.request_id, "path": request.url.path},
    )
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "internal_analysis_error",
                "message": "The analysis could not be completed.",
            }
        },
    )


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
def readiness() -> dict[str, str]:
    """Report process readiness without implying experiment validity."""
    return {"status": "ready"}


@app.get("/version")
def version() -> dict[str, str]:
    return {"name": "experimentlens", "version": __version__}


@app.get("/metrics")
def metrics_snapshot() -> dict[str, Any]:
    """Return safe process-local aggregates; no request payloads are retained."""
    return metrics.snapshot()


def _issue_payload(issue: DatasetIssue) -> CsvIssuePayload:
    return CsvIssuePayload(
        code=issue.code,
        severity=issue.severity.value,
        row_numbers=list(issue.row_numbers[:50]),
        row_identifiers=list(issue.row_identifiers[:50]),
        affected_column=issue.affected_column,
        message=issue.message,
        evidence=issue.evidence,
        remediation=issue.remediation,
    )


def _resolve_csv_window(
    csv_content: str,
    timestamp_column: str,
    start_text: str | None,
    end_text: str | None,
) -> tuple[datetime, datetime, bool, list[str]]:
    start_clean = start_text.strip() if start_text else ""
    end_clean = end_text.strip() if end_text else ""
    if bool(start_clean) != bool(end_clean):
        raise SchemaError(
            "Provide both experiment_start and experiment_end, or leave both blank to auto-detect."
        )

    detected_columns: list[str] = []
    timestamps: list[datetime] = []
    try:
        reader = csv.DictReader(io.StringIO(csv_content, newline=""))
        if reader.fieldnames is not None:
            detected_columns = [str(name) for name in reader.fieldnames]
        if not start_clean and not end_clean and timestamp_column in detected_columns:
            for row in reader:
                parsed = parse_timestamp(row.get(timestamp_column) or "")
                if parsed is not None:
                    timestamps.append(parsed)
    except csv.Error as exc:
        raise UnreadableInputError("malformed CSV input") from exc

    if start_clean and end_clean:
        start = parse_timestamp(start_clean)
        end = parse_timestamp(end_clean)
        if start is None or end is None:
            raise SchemaError(
                "experiment_start and experiment_end must be valid timezone-aware ISO timestamps."
            )
        return start, end, False, detected_columns

    if not timestamps:
        return (
            datetime(1970, 1, 1, tzinfo=timezone.utc),
            datetime(9999, 12, 31, 23, 59, 59, tzinfo=timezone.utc),
            True,
            detected_columns,
        )
    earliest = min(timestamps)
    latest = max(timestamps) + timedelta(microseconds=1)
    return earliest, latest, True, detected_columns


@app.post("/api/v1/ingestion/csv", response_model=CsvIngestionResponse, status_code=200)
def ingest_csv_upload(request: CsvIngestionRequest) -> CsvIngestionResponse | JSONResponse:
    """Validate and aggregate a raw user-level CSV into auditable arm counts."""
    try:
        if len(request.csv_content.encode("utf-8")) > runtime_config.max_csv_bytes:
            return JSONResponse(
                status_code=413,
                content={
                    "error": {
                        "code": "request_too_large",
                        "message": "CSV content exceeds the configured size limit.",
                    }
                },
            )
        schema = DatasetSchema(
            required_columns=(
                request.user_id_column.strip(),
                request.group_column.strip(),
                request.conversion_column.strip(),
                request.timestamp_column.strip(),
            ),
            user_id_column=request.user_id_column.strip(),
            group_column=request.group_column.strip(),
            conversion_column=request.conversion_column.strip(),
            timestamp_column=request.timestamp_column.strip(),
        )
        start, end, auto_detected, detected_columns = _resolve_csv_window(
            request.csv_content,
            schema.timestamp_column,
            request.experiment_start,
            request.experiment_end,
        )
        config = DatasetConfig(
            experiment_start=start,
            experiment_end=end,
            expected_treatment_share=request.expected_treatment_share,
            schema=schema,
        )
        result = ingest_csv(
            io.StringIO(request.csv_content),
            config,
            max_bytes=runtime_config.max_csv_bytes,
        )
    except (SchemaError, UnreadableInputError) as exc:
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "invalid_csv_input",
                    "message": str(exc),
                    "details": [],
                }
            },
        )

    control_arm, treatment_arm = result.summary.to_arm_counts()
    return CsvIngestionResponse(
        dataset_hash=result.dataset_hash,
        has_blocking_issues=result.has_blocking_issues,
        window_auto_detected=auto_detected,
        experiment_start=start.isoformat().replace("+00:00", "Z"),
        experiment_end=end.isoformat().replace("+00:00", "Z"),
        detected_columns=detected_columns,
        control=ArmRequest(
            assignment_count=control_arm.assignment_count,
            records_received=control_arm.records_received,
            eligible_count=control_arm.eligible_count,
            success_count=control_arm.success_count,
            missing_count=control_arm.missing_count,
            invalid_count=control_arm.invalid_count,
            excluded_count=control_arm.excluded_count,
            duplicate_count=control_arm.duplicate_count,
            valid_count=control_arm.valid_count,
        ),
        treatment=ArmRequest(
            assignment_count=treatment_arm.assignment_count,
            records_received=treatment_arm.records_received,
            eligible_count=treatment_arm.eligible_count,
            success_count=treatment_arm.success_count,
            missing_count=treatment_arm.missing_count,
            invalid_count=treatment_arm.invalid_count,
            excluded_count=treatment_arm.excluded_count,
            duplicate_count=treatment_arm.duplicate_count,
            valid_count=treatment_arm.valid_count,
        ),
        cross_group_count=result.summary.cross_group_user_count,
        summary={
            "total_raw_rows": result.summary.total_raw_rows,
            "rows_retained": result.summary.rows_retained,
            "rows_excluded": result.summary.rows_excluded,
            "rows_missing_required_values": result.summary.rows_missing_required_values,
            "rows_invalid_values": result.summary.rows_invalid_values,
            "rows_outside_time_window": result.summary.rows_outside_time_window,
            "unique_assigned_users": result.summary.unique_assigned_users,
            "duplicate_user_count": result.summary.duplicate_user_count,
            "cross_group_user_count": result.summary.cross_group_user_count,
            "per_category_exclusion_counts": result.summary.per_category_exclusion_counts,
            "column_mapping": result.summary.column_mapping,
        },
        issues=[_issue_payload(issue) for issue in result.issues],
        preview=result.preview(limit=request.preview_limit),
    )


class ContinuousArmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(default="arm", min_length=1)
    count: StrictInt = Field(ge=2)
    mean: float
    std_dev: float = Field(ge=0)


class ContinuousAnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    experiment_id: str = Field(min_length=1)
    metric_name: str = Field(default="revenue_per_user", min_length=1)
    control: ContinuousArmRequest
    treatment: ContinuousArmRequest
    alpha: float = Field(default=0.05, gt=0, lt=1)
    confidence_level: float = Field(default=0.95, gt=0, lt=1)
    mde_value: float | None = Field(default=None, gt=0)
    metric_direction: Direction = Direction.HIGHER


class ContinuousCsvRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    experiment_id: str = Field(min_length=1)
    metric_name: str = Field(default="revenue", min_length=1)
    csv_content: str = Field(min_length=1)
    value_column: str = Field(default="revenue", min_length=1)
    group_column: str = Field(default="group", min_length=1)
    control_label: str = Field(default="control", min_length=1)
    treatment_label: str = Field(default="treatment", min_length=1)
    alpha: float = Field(default=0.05, gt=0, lt=1)
    confidence_level: float = Field(default=0.95, gt=0, lt=1)
    mde_value: float | None = Field(default=None, gt=0)
    metric_direction: Direction = Direction.HIGHER


class MultiArmBinaryArmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    eligible_count: StrictInt = Field(ge=1)
    success_count: StrictInt = Field(ge=0)


class MultiArmAnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    experiment_id: str = Field(min_length=1)
    control: MultiArmBinaryArmRequest
    variants: list[MultiArmBinaryArmRequest] = Field(min_length=1, max_length=20)
    alpha: float = Field(default=0.05, gt=0, lt=1)
    confidence_level: float = Field(default=0.95, gt=0, lt=1)
    correction: CorrectionMethod = "holm"


class GuardrailMetricRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    metric_type: Literal["binary", "continuous"]
    direction: Direction = Direction.HIGHER
    max_regression: float | None = Field(default=None, gt=0)
    control: dict[str, int | float]
    treatment: dict[str, int | float]


class GuardrailRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    alpha: float = Field(default=0.05, gt=0, lt=1)
    guardrails: list[GuardrailMetricRequest] = Field(min_length=1, max_length=20)


@app.post("/api/v1/analyses/continuous", status_code=200)
def create_continuous_analysis(request: ContinuousAnalysisRequest) -> dict[str, object]:
    """Compare two arms on a continuous metric (e.g. revenue, AOV, latency)."""
    result = analyze_continuous(
        experiment_id=request.experiment_id,
        metric_name=request.metric_name,
        control=ContinuousArmSummary(**request.control.model_dump()),
        treatment=ContinuousArmSummary(**request.treatment.model_dump()),
        alpha=request.alpha,
        confidence_level=request.confidence_level,
        mde_value=request.mde_value,
        metric_direction=request.metric_direction,
    )
    _finite(result)
    return result


@app.post("/api/v1/analyses/continuous/csv", status_code=200, response_model=None)
def create_continuous_csv_analysis(request: ContinuousCsvRequest) -> dict[str, object] | JSONResponse:
    """Extract a numeric column (e.g. revenue) from CSV and run Welch's t-test."""
    if len(request.csv_content.encode("utf-8")) > runtime_config.max_csv_bytes:
        return JSONResponse(
            status_code=413,
            content={
                "error": {
                    "code": "request_too_large",
                    "message": "CSV content exceeds the configured size limit.",
                }
            },
        )
    control, treatment, skipped_rows = extract_continuous_from_csv(
        request.csv_content,
        value_column=request.value_column.strip(),
        group_column=request.group_column.strip(),
        control_label=request.control_label.strip(),
        treatment_label=request.treatment_label.strip(),
    )
    result = analyze_continuous(
        experiment_id=request.experiment_id,
        metric_name=request.metric_name,
        control=control,
        treatment=treatment,
        alpha=request.alpha,
        confidence_level=request.confidence_level,
        mde_value=request.mde_value,
        metric_direction=request.metric_direction,
    )
    result["skipped_rows"] = skipped_rows
    result["value_column"] = request.value_column.strip()
    _finite(result)
    return result


@app.post("/api/v1/analyses/multi-arm", status_code=200)
def create_multi_arm_analysis(request: MultiArmAnalysisRequest) -> dict[str, object]:
    """Analyze an A/B/C+ binary conversion test with multiple-testing correction."""
    result = analyze_multi_arm_binary(
        experiment_id=request.experiment_id,
        control=BinaryArmSimple(**request.control.model_dump()),
        variants=[BinaryArmSimple(**variant.model_dump()) for variant in request.variants],
        alpha=request.alpha,
        confidence_level=request.confidence_level,
        correction=request.correction,
    )
    _finite(result)
    return result


@app.post("/api/v1/analyses/guardrails", status_code=200)
def check_guardrails(request: GuardrailRequest) -> dict[str, object]:
    """Evaluate secondary guardrail metrics for statistically significant regressions."""
    result = evaluate_guardrails(
        [item.model_dump() for item in request.guardrails],
        alpha=request.alpha,
    )
    _finite(result)
    return result


@app.post("/api/v1/analyses", response_model=AnalysisResponse, status_code=200)
def create_analysis(request: AnalysisRequest, http_request: Request) -> AnalysisResponse:
    prior_looks = store.count_prior_looks(request.experiment_id)
    experiment = _domain_input(request, prior_looks=prior_looks)
    service_result = analyze_experiment(experiment)
    payload = service_result.analysis.to_dict()
    _finite(payload)
    artifact = ReportGenerationService().generate(
        experiment,
        service_result.analysis,
        service_result.reason_codes,
    )
    saved = store.save_run(
        experiment_id=service_result.analysis.experiment_id,
        analysis_status=service_result.analysis.analysis_status.value,
        verdict=None if service_result.analysis.verdict is None else service_result.analysis.verdict.value,
        reliability=service_result.analysis.reliability.value,
        request_data=request.model_dump(mode="json"),
        analysis_data=payload,
        report_json_data=artifact.to_dict(),
        report_html=artifact.html,
        report_filename_json=artifact.download_filename(),
        report_filename_html=safe_report_filename(request.experiment_id, "html"),
    )
    response = AnalysisResponse(
        experiment_id=service_result.analysis.experiment_id,
        analysis=AnalysisPayload.model_validate(payload),
        reason_codes=list(service_result.reason_codes),
        run_id=saved.run_id,
        look_number=saved.look_number,
        prior_looks=prior_looks,
        created_at=saved.created_at,
    )
    if response.analysis.analysis_status == "blocked":
        metrics.record_analysis(
            analysis_status="blocked",
            evidence_status=response.analysis.evidence_status,
            method=response.analysis.selected_method,
            warning_codes=tuple(warning.code for warning in response.analysis.warnings),
        )
        logger.warning(
            "analysis_blocked",
            extra={
                "request_id": http_request.state.request_id,
                "reason_code_count": len(response.reason_codes),
            },
        )
    else:
        metrics.record_analysis(
            analysis_status=response.analysis.analysis_status,
            evidence_status=response.analysis.evidence_status,
            method=response.analysis.selected_method,
            warning_codes=tuple(warning.code for warning in response.analysis.warnings),
        )
        logger.info(
            "analysis_completed",
            extra={
                "request_id": http_request.state.request_id,
                "analysis_status": response.analysis.analysis_status,
                "evidence_status": response.analysis.evidence_status,
            },
        )
    return response


def _generate_report(request: AnalysisRequest) -> ReportArtifact:
    experiment = _domain_input(request)
    service_result = analyze_experiment(experiment)
    artifact = ReportGenerationService().generate(
        experiment,
        service_result.analysis,
        service_result.reason_codes,
    )
    return artifact


@app.get("/api/v1/history", status_code=200)
def list_history(limit: int = 50, experiment_id: str | None = None) -> dict[str, Any]:
    """List saved experiment analyses from SQLite history."""
    runs = store.list_runs(limit=limit, experiment_id=experiment_id)
    return {"runs": runs, "count": len(runs)}


@app.get("/api/v1/history/{run_id}", status_code=200, response_model=None)
def get_history_run(run_id: str) -> dict[str, Any] | JSONResponse:
    """Return a single saved analysis run."""
    run = store.get_run(run_id)
    if run is None:
        return JSONResponse(
            status_code=404,
            content={"error": {"code": "not_found", "message": "Saved analysis run not found."}},
        )
    return run


@app.delete("/api/v1/history/{run_id}", status_code=200, response_model=None)
def delete_history_run(run_id: str) -> dict[str, Any] | JSONResponse:
    """Delete a saved analysis run from history."""
    if not store.delete_run(run_id):
        return JSONResponse(
            status_code=404,
            content={"error": {"code": "not_found", "message": "Saved analysis run not found."}},
        )
    return {"deleted": True, "run_id": run_id}


@app.get("/api/v1/reports/{run_id}/json", response_model=None)
def get_saved_json_report(run_id: str) -> JSONResponse:
    """Serve a previously saved JSON report without recalculating."""
    saved = store.get_report(run_id, "json")
    if saved is None:
        return JSONResponse(
            status_code=404,
            content={"error": {"code": "not_found", "message": "Saved report not found."}},
        )
    content, filename = saved
    return JSONResponse(
        content=json.loads(content),
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/api/v1/reports/{run_id}/html", response_model=None)
def get_saved_html_report(run_id: str) -> HTMLResponse | JSONResponse:
    """Serve a previously saved HTML report without recalculating."""
    saved = store.get_report(run_id, "html")
    if saved is None:
        return JSONResponse(
            status_code=404,
            content={"error": {"code": "not_found", "message": "Saved report not found."}},
        )
    content, filename = saved
    return HTMLResponse(
        content=content,
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


@app.post("/api/v1/reports/json")
def create_json_report(request: AnalysisRequest) -> JSONResponse:
    """Return the typed, canonical JSON report with a stable download filename."""
    artifact = _generate_report(request)
    filename = artifact.download_filename()
    return JSONResponse(
        content=artifact.to_dict(),
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/api/v1/reports/html")
def create_html_report(request: AnalysisRequest) -> HTMLResponse:
    """Return print-friendly semantic HTML; native PDF is intentionally unavailable."""
    artifact = _generate_report(request)
    filename = safe_report_filename(request.experiment_id, "html")
    return HTMLResponse(
        content=artifact.html,
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )
