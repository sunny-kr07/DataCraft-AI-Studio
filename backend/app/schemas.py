import re
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DatasetMetadata(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    original_filename: str
    file_type: Literal["csv", "xlsx"]
    size_bytes: int
    row_count: int
    column_count: int
    original_fingerprint: str
    active_version: int
    status: Literal["ready"]
    created_at: datetime


class DatasetList(BaseModel):
    datasets: list[DatasetMetadata]


class AuthUser(BaseModel):
    id: str
    email: str
    created_at: datetime


class AuthRegisterRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=12, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_and_validate_email(cls, value: str) -> str:
        email = value.strip().casefold()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            raise ValueError("Enter a valid email address.")
        return email


class AuthLoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_and_validate_email(cls, value: str) -> str:
        email = value.strip().casefold()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            raise ValueError("Enter a valid email address.")
        return email


class DatasetDeletionResponse(BaseModel):
    id: str
    deleted: Literal[True]


class PreviewResponse(BaseModel):
    columns: list[str]
    rows: list[dict[str, Any]]
    row_count: int
    limit: int
    offset: int


class ColumnProfile(BaseModel):
    name: str
    inferred_type: str
    role: str
    missing_count: int
    missing_percent: float
    distinct_count: int
    sample_values: list[Any]
    statistics: dict[str, Any] | None = None
    most_common: Any | None = None


class ProfileResponse(BaseModel):
    row_count: int
    column_count: int
    missing_cells: int
    missing_percent: float
    duplicate_rows: int
    columns: list[ColumnProfile]


class ChartRequest(BaseModel):
    chart_type: Literal["bar", "line", "scatter", "histogram"]
    x_column: str = Field(min_length=1, max_length=200)
    y_column: str | None = Field(default=None, max_length=200)
    aggregation: Literal["sum", "mean", "count"] = "sum"
    max_points: int = Field(default=100, ge=10, le=500)
    filter_column: str | None = Field(default=None, min_length=1, max_length=200)
    filter_value: str | None = Field(default=None, max_length=500)


class ChartPoint(BaseModel):
    x: Any
    y: int | float


class ChartResponse(BaseModel):
    chart_type: Literal["bar", "line", "scatter", "histogram"]
    x_label: str
    y_label: str
    points: list[ChartPoint]
    note: str | None = None


class AnomalyRequest(BaseModel):
    columns: list[str] | None = Field(default=None, max_length=20)


class AnomalyValue(BaseModel):
    row_number: int
    value: int | float
    lower_bound: float
    upper_bound: float


class AnomalyColumn(BaseModel):
    column: str
    method: Literal["1.5xIQR"]
    anomaly_count: int
    truncated: bool
    anomalies: list[AnomalyValue]


class AnomalyResponse(BaseModel):
    method: Literal["1.5xIQR"]
    note: str
    columns: list[AnomalyColumn]


class AnalystRequest(BaseModel):
    question: str = Field(min_length=5, max_length=2000)
    provider_data_consent: bool
    mode: Literal["auto", "tool", "sql"] = "tool"
    save_history: bool = False
    session_id: UUID | None = None

    @field_validator("question")
    @classmethod
    def question_must_not_be_blank(cls, value: str) -> str:
        question = value.strip()
        if not question:
            raise ValueError("Question cannot be blank.")
        return question


class AnalystEvidence(BaseModel):
    id: str
    label: str
    value: Any
    method: str
    source_columns: list[str]


class AnalystResponse(BaseModel):
    question: str
    status: Literal["answered", "unsupported", "blocked"]
    answer: str
    execution: dict[str, Any]
    proposal: dict[str, Any]
    result: dict[str, Any] | None
    evidence: list[AnalystEvidence]
    warnings: list[str]
    analysis_id: str | None = None
    history_saved: bool = False
    created_at: datetime | None = None
    dataset_version: int | None = None
    session_id: str | None = None


class AnalystSessionCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=100)

    @field_validator("title")
    @classmethod
    def title_must_not_be_blank(cls, value: str) -> str:
        title = value.strip()
        if not title:
            raise ValueError("Session title cannot be blank.")
        return title


class AnalystSession(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime
    message_count: int = 0


class AnalystSessionList(BaseModel):
    sessions: list[AnalystSession]


class AnalystSessionMessage(BaseModel):
    id: str
    question: str
    requested_mode: Literal["auto", "tool", "sql"]
    status: Literal["answered", "unsupported", "blocked"]
    response: AnalystResponse
    dataset_version: int
    created_at: datetime


class AnalystSessionDetail(AnalystSession):
    messages: list[AnalystSessionMessage]


class AnalystHistoryItem(BaseModel):
    id: str
    question: str
    requested_mode: Literal["auto", "tool", "sql"]
    status: Literal["answered", "unsupported", "blocked"]
    answer: str
    execution_mode: str
    dataset_version_id: str
    dataset_version: int
    created_at: datetime


class AnalystHistoryList(BaseModel):
    analyses: list[AnalystHistoryItem]


class BusinessInsightMetric(BaseModel):
    id: str
    label: str
    value: Any
    unit: str | None = None
    note: str | None = None


class BusinessInsightChartPoint(BaseModel):
    label: str
    value: int | float


class BusinessInsightChart(BaseModel):
    type: Literal["bar", "line"]
    x_label: str
    y_label: str
    points: list[BusinessInsightChartPoint]


class BusinessInsight(BaseModel):
    id: str
    category: Literal[
        "kpi", "trend", "anomaly", "profitability", "segment", "quality"
    ]
    title: str
    severity: Literal["low", "medium", "high"]
    summary: str
    method: str
    source_columns: list[str]
    metrics: list[BusinessInsightMetric]
    chart: BusinessInsightChart | None = None
    explanation: str | None = None
    recommendation: str | None = None
    evidence_ids: list[str]


class BusinessInsightsResponse(BaseModel):
    row_count: int
    column_count: int
    insights: list[BusinessInsight]
    narrative_generated: bool
    limitations: list[str]
    narrative_source: Literal["gemini", "deterministic"] = "deterministic"
    provider_warning: str | None = None


class BusinessInsightsExplainRequest(BaseModel):
    provider_data_consent: bool


class BusinessInsightsFollowupRequest(BaseModel):
    question: str = Field(min_length=5, max_length=1000)
    provider_data_consent: bool

    @field_validator("question")
    @classmethod
    def followup_must_not_be_blank(cls, value: str) -> str:
        question = value.strip()
        if not question:
            raise ValueError("Question cannot be blank.")
        return question


class BusinessInsightsFollowupResponse(BaseModel):
    answer: str
    evidence_ids: list[str]
    source: Literal["gemini", "deterministic"] = "gemini"
    provider_warning: str | None = None


class HealthResponse(BaseModel):
    status: Literal["ok"]
    version: str


class ApiError(BaseModel):
    code: str
    message: str
    request_id: str


class ErrorEnvelope(BaseModel):
    error: ApiError


class CleaningOperationResponse(BaseModel):
    id: str
    dataset_version_id: str
    operation_type: str
    column_name: str | None
    parameters: dict[str, Any]
    status: Literal["proposed", "approved", "rejected", "applied", "failed"]
    rows_affected: int | None
    cells_affected: int | None
    before_metrics: dict[str, Any] | None = None
    after_metrics: dict[str, Any] | None = None
    created_at: datetime
    applied_at: datetime | None = None


class CleaningProposalList(BaseModel):
    proposals: list[CleaningOperationResponse]


class CleaningPreviewRequest(BaseModel):
    operation_ids: list[str] = Field(min_length=1, max_length=50)


class CleaningPreviewResponse(BaseModel):
    before: dict[str, Any]
    after: dict[str, Any]
    before_rows: list[dict[str, Any]]
    after_rows: list[dict[str, Any]]
    operations: list[CleaningOperationResponse]
    rows_affected: int
    cells_affected: int


class DatasetVersionResponse(BaseModel):
    id: str
    version_number: int
    parent_version_id: str | None
    change_summary: dict[str, Any]
    created_at: datetime
    is_active: bool


class DatasetVersionList(BaseModel):
    versions: list[DatasetVersionResponse]
