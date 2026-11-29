"""ExperimentLens Version 1 statistical core."""

__version__ = "0.1.0"

from .analysis import analyze
from .dataset_models import (
    ArmSummary,
    DatasetConfig,
    DatasetIssue,
    DatasetSchema,
    DatasetSummary,
    IngestionResult,
    IssueSeverity,
)
from .ingestion import ingest_csv
from .models import (
    AnalysisConfig,
    AnalysisResult,
    ArmCounts,
    BinaryExperimentInput,
    Direction,
    PreRegistrationStatus,
    WarningSeverity,
)
from .reports import (
    DatasetHash,
    ReportArtifact,
    ReportGenerationService,
    ReportMetadata,
    canonical_experiment_payload,
    dataset_hash,
    verify_dataset_hash,
)
from .service import AnalysisService, ServiceResult, analyze_experiment

__all__ = [
    "AnalysisConfig",
    "AnalysisResult",
    "AnalysisService",
    "ArmCounts",
    "ArmSummary",
    "BinaryExperimentInput",
    "DatasetConfig",
    "DatasetHash",
    "DatasetIssue",
    "DatasetSchema",
    "DatasetSummary",
    "Direction",
    "IngestionResult",
    "IssueSeverity",
    "PreRegistrationStatus",
    "ReportArtifact",
    "ReportGenerationService",
    "ReportMetadata",
    "ServiceResult",
    "WarningSeverity",
    "analyze",
    "analyze_experiment",
    "canonical_experiment_payload",
    "dataset_hash",
    "ingest_csv",
    "verify_dataset_hash",
]
