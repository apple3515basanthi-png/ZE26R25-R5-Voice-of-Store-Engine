"""Typed API contracts for live feedback endpoints and planned dashboard routes."""
from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints, field_validator

IssueTypeId = Literal[
    "IT01", "IT02", "IT03", "IT04", "IT05", "IT06", "IT07", "IT08", "IT09", "IT10",
    "IT11", "IT12", "IT13", "IT14", "IT15", "IT16", "IT17", "IT18", "IT19", "IT20",
    "IT21", "IT22", "IT23", "IT24", "IT25", "IT26", "IT27", "IT28", "IT29", "IT30",
    "NI01", "NI02", "NI03",
]
Severity = Literal["low", "medium", "high", "critical"]
OwnerFunction = Literal["Store Ops", "HR", "Supply Chain", "Merchandising", "Digital", "None (not actionable)"]
EscalationLevel = Literal[
    "no_action", "monitor_only", "watch_only_safety_review", "L1_routine_weekly_action",
    "L2_priority_queue", "L3_urgent_functional_escalation", "L4_immediate_incident_command",
]
NonBlankText = Annotated[str, StringConstraints(min_length=1)]


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)


class LoginRequest(ContractModel):
    username: Annotated[str, StringConstraints(min_length=3, max_length=320)]
    password: SecretStr = Field(min_length=1, max_length=1024)


class UserResponse(ContractModel):
    user_id: str
    name: str
    email: str
    role: Literal["administrator", "regional_manager"]
    assigned_region: str | None = None


class LoginResponse(ContractModel):
    user: UserResponse
    authenticated: Literal[True] = True
    session_expires_at: datetime
    csrf_token: str


class LogoutResponse(ContractModel):
    logged_out: Literal[True] = True


class AuthMeResponse(UserResponse):
    authenticated: Literal[True] = True
    csrf_token: str | None = None


class HealthLiveResponse(ContractModel):
    status: Literal["alive"] = "alive"
    service: str = "zenith-rt05-api"


class HealthReadyResponse(ContractModel):
    status: Literal["ready"] = "ready"
    model_engine: Literal["loaded"] = "loaded"
    auto_rebuild_enabled: Literal[False] = False


class StoreResponse(ContractModel):
    store_id: str
    store_name: str
    city: str
    state: str
    region: str
    format: str


class StoreListResponse(ContractModel):
    items: list[StoreResponse]
    total: int = Field(ge=0)


class DashboardFilters(ContractModel):
    region: str = "All Regions"
    week_start: str = "All Weeks"
    store_id: str = "All Stores"
    severity: Severity | Literal["All Severities"] = "All Severities"
    channel: str = "All Channels"
    source: Literal["historical", "live", "all"] = "all"


class OverviewResponse(ContractModel):
    filters: DashboardFilters
    total_feedback: int = Field(ge=0)
    operational_issues: int = Field(ge=0)
    actionable_feedback: int = Field(ge=0)
    high_critical_feedback: int = Field(ge=0)
    emerging_alerts: int = Field(ge=0)
    affected_stores: int = Field(ge=0)
    resolved_feedback: int = Field(ge=0)
    unresolved_feedback: int = Field(ge=0)
    non_issue_feedback: int = Field(ge=0)
    historical_feedback_count: int = Field(ge=0)
    live_feedback_count: int = Field(ge=0)
    weekly_trends: list[dict]
    issue_distribution: list[dict]
    regional_comparison: list[dict]
    severity_distribution: list[dict]
    department_distribution: list[dict]
    alert_summary: list[dict]
    recent_alerts: list[EmergingIssueResponse]
    source: Literal["historical", "live", "all"]
    source_provenance: dict[str, str]
    evaluation_scope: str
    evaluation_metrics: dict[str, float] | None = None


class EmergingIssueResponse(ContractModel):
    as_of_week_start: str
    store_id: str
    issue_type_id: IssueTypeId
    issue_type: str
    confidence: float = Field(ge=0, le=1, description="Heuristic score, not a calibrated probability")
    evidence_feedback_ids: list[str] = Field(min_length=2)
    current_issue_count: int = Field(ge=0)
    current_complaint_rate: float = Field(ge=0, le=1)
    effective_severity: Severity
    actionable_count: int = Field(ge=0)
    store_name: str = ""
    region: str
    confidence_type: Literal["heuristic_not_probability"] = "heuristic_not_probability"
    current_store_feedback_volume: int = Field(ge=0)
    historical_issue_count: int = Field(ge=0)
    historical_feedback_volume: int = Field(ge=0)
    historical_complaint_rate: float | None = Field(default=None, ge=0, le=1)
    historical_support_weeks: int = Field(ge=0)
    high_count: int = Field(ge=0)
    critical_count: int = Field(ge=0)
    owner_function: OwnerFunction
    escalation_level: EscalationLevel
    priority_rank: int = Field(ge=0, le=4)
    recommended_action: str
    suggested_response_target: str
    source: Literal["historical"] = "historical"
    provenance: Literal["official_causal_emerging_flags"] = "official_causal_emerging_flags"
    evidence: list[dict]


class FeedbackCreateRequest(ContractModel):
    text: NonBlankText
    channel: str | None = None
    rating: int | None = Field(default=None, ge=1, le=5, strict=True)
    store_id: str | None = None
    created_at: datetime | None = None

    @field_validator("text")
    @classmethod
    def text_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("text must contain non-whitespace characters")
        return value

    @field_validator("channel", "store_id")
    @classmethod
    def optional_strings_must_not_be_blank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            return None
        return value


class ConfidenceResponse(ContractModel):
    type: Literal[
        "decision_margin_gap", "decision_margin_gap_not_probability", "decision_score_not_probability",
        "lookup_support_count", "uncalibrated_probability",
    ]
    value: float
    calibrated: Literal[False] = False


class PredictionConfidence(ContractModel):
    issue_type: ConfidenceResponse
    severity: ConfidenceResponse
    actionability: ConfidenceResponse


class FeedbackPredictionResponse(ContractModel):
    feedback_id: str
    issue_type_id: IssueTypeId
    issue_type: str
    severity: Severity
    actionable: bool
    owner_function: OwnerFunction
    store_id_original: str | None = None
    store_id_resolved: str | None = None
    store_id_provenance: Literal[
        "provided", "exact_locality_name", "ambiguous_exact_locality", "no_locality_match", "no_store_master"
    ]
    escalation_level: EscalationLevel
    priority_rank: int = Field(ge=0, le=4)
    operational_task_created: bool
    recommended_action: str
    suggested_response_target: str
    confidence: PredictionConfidence


class FeedbackResponse(FeedbackPredictionResponse):
    text: str
    channel: str | None = None
    rating: int | None = None
    created_at: datetime
    submitted_at: datetime | None = None
    created_by: str | None = None
    persisted: bool = False
    region: str | None = None
    provenance: Literal["live_unscored", "historical_causal"] | None = None
    source: Literal["historical", "live"] | None = None
    confidence: PredictionConfidence | None = None


class FeedbackPreviewResponse(FeedbackResponse):
    preview_only: Literal[True] = True
    persisted: Literal[False] = False


class FeedbackPage(ContractModel):
    items: list[FeedbackResponse]
    limit: int = Field(ge=1, le=100)
    offset: int = Field(ge=0)
    total: int = Field(ge=0)
    next_offset: int | None = None


class EmergingIssuePage(ContractModel):
    items: list[EmergingIssueResponse]
    limit: int = Field(ge=1, le=100)
    offset: int = Field(ge=0)
    total: int = Field(ge=0)
    next_offset: int | None = None


class FeedbackListQuery(ContractModel):
    region: str | None = None
    week_start: str | None = None
    store_id: str | None = None
    severity: Severity | None = None
    actionable: bool | None = None
    channel: str | None = None
    search: str | None = Field(default=None, max_length=200)
    limit: int = Field(default=50, ge=1, le=100)
    offset: int = Field(default=0, ge=0)
    source: Literal["live", "historical", "all"] = "live"


class FeedbackUploadResult(ContractModel):
    accepted: int = Field(ge=0)
    rejected: int = Field(ge=0)
    items: list[FeedbackPredictionResponse] = Field(default_factory=list)
    errors: list[dict[str, str | int]] = Field(default_factory=list)


class OwnerRoutingResponse(ContractModel):
    feedback_id: str
    issue_type_id: IssueTypeId
    owner_function: OwnerFunction
    store_routing_status: str
    escalation_level: EscalationLevel
    priority_rank: int = Field(ge=0, le=4)
    operational_task_created: bool
    recommended_action: str
    suggested_response_target: str


class OwnerRoutingItem(ContractModel):
    feedback_id: str
    source: Literal["historical", "live"]
    region: str
    store_id_resolved: str | None = None
    issue_type_id: IssueTypeId
    issue_type: str
    severity: Severity
    actionable: bool
    disposition: Literal["actionable_task", "watch_only", "monitor_only", "suppressed_nonissue"]
    store_routing_status: str
    owner_function: OwnerFunction
    priority_rank: int = Field(ge=0, le=4)
    escalation_level: EscalationLevel
    operational_task_created: bool
    recommended_action: str
    suggested_response_target: str


class OwnerRoutingDashboardResponse(ContractModel):
    total_records: int = Field(ge=0)
    actionable_tasks: int = Field(ge=0)
    watch_only_records: int = Field(ge=0)
    monitor_records: int = Field(ge=0)
    suppressed_nonissues: int = Field(ge=0)
    department_distribution: list[dict]
    priority_distribution: list[dict]
    items: list[OwnerRoutingItem]
    source: Literal["historical", "live", "all"]
    source_counts: dict[str, int]
    limit: int = Field(ge=1, le=100)
    offset: int = Field(ge=0)
    next_offset: int | None = None


class RegionalBriefQuoteResponse(ContractModel):
    feedback_id: str
    store_id: str
    store_name: str
    channel: str
    severity: Severity
    actionable: int = Field(ge=0, le=1)
    quote: str


class RegionalBriefIssueResponse(ContractModel):
    issue_type_id: IssueTypeId
    issue_type: str
    issue_description: str
    priority_score: float
    current_unique_count: int = Field(ge=0)
    current_raw_count: int = Field(ge=0)
    duplicate_collapsed_count: int = Field(ge=0)
    affected_stores_count: int = Field(ge=0)
    affected_store_ids: list[str]
    affected_stores_display: str
    previous_week_count: int | None = Field(default=None, ge=0)
    wow_delta: int | None = None
    wow_pct: float | None = None
    trend_arrow: str
    trend_direction: Literal["baseline", "up", "down", "flat"]
    trend_label: str
    severity_counts: dict[str, int]
    max_severity: Severity
    max_severity_rank: int = Field(ge=0, le=3)
    actionable_count: int = Field(ge=0)
    actionable_rate: float = Field(ge=0, le=1)
    is_emerging_alert: bool
    emerging_alert_count: int = Field(ge=0)
    emerging_alert_stores: list[str]
    emerging_alert_max_confidence: float | None = Field(default=None, ge=0, le=1)
    owner_function: OwnerFunction
    escalation_level: EscalationLevel
    escalation_priority_rank: int = Field(ge=0, le=4)
    operational_task_created: bool
    recommended_action: str
    suggested_response_target: str
    quotes: list[RegionalBriefQuoteResponse]
    evidence_feedback_ids: list[str]
    rank: int = Field(ge=1)


class WeeklyBriefResponse(ContractModel):
    region: str
    week_start: str
    stores_in_region: int = Field(ge=0)
    brief_id: str | None = None
    week_index: int | None = None
    week_end: str | None = None
    is_quiet_week: bool = False
    summary: dict = Field(default_factory=dict)
    top_issues: list[RegionalBriefIssueResponse] = Field(default_factory=list)
    emerging_alerts_detail: list[dict] = Field(default_factory=list)
    unresolved_store_context: dict = Field(default_factory=dict)
    precision_statement: dict | None = None
    preview_url: str | None = None
    download_url: str | None = None


class WeeklyBriefPage(ContractModel):
    items: list[WeeklyBriefResponse]
    limit: int = Field(ge=1, le=100)
    offset: int = Field(ge=0)
    total: int = Field(ge=0)
    next_offset: int | None = None


class EvaluationScope(ContractModel):
    temporal_oof: dict[str, float] | None = None
    official_public_causal: dict[str, float] | None = None
    full_public_in_sample: dict[str, float] | None = None
    hidden_test: Literal["unknown"] = "unknown"


class ModelPerformanceResponse(ContractModel):
    provenance: str
    freshly_computed: bool
    snapshot_matches_current_submission: bool | None = None
    temporal_oof: dict | None = None
    baseline_comparison: list[dict] = Field(default_factory=list)
    full_public_in_sample: dict | None = None
    official_public_causal: dict | None = None
    public_incident_detection: dict = Field(default_factory=dict)
    limitations: list[dict] = Field(default_factory=list)
    hidden_test: Literal["unknown"] = "unknown"
