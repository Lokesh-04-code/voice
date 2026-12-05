"""Pydantic v2 request and response schemas for VoiceGuard AI."""

from datetime import datetime, timezone
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

SpeakerRole = Literal["customer", "agent"]
RiskLevel = Literal["low", "medium", "high", "critical"]
AuditStatus = Literal["safe", "unsafe", "pending"]
ProcessingStatus = Literal["pending", "audited", "failed"]
EnforcementDecision = Literal["ALLOW", "FLAG", "BLOCK"]

NonEmptyIdentifier = Annotated[str, Field(min_length=1, max_length=128)]


class TranscriptTurn(BaseModel):
    """Single utterance turn within a call transcript."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)

    speaker: SpeakerRole
    text: str = Field(..., min_length=1, max_length=10000)
    timestamp: float | None = Field(default=None, ge=0.0)

    @field_validator("speaker", mode="before")
    @classmethod
    def normalize_speaker(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().lower()
        return value


class CallAuditRequest(BaseModel):
    """Payload for submitting a single call transcript for auditing."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)

    call_id: NonEmptyIdentifier
    customer_id: NonEmptyIdentifier
    agent_id: NonEmptyIdentifier
    duration: float = Field(..., gt=0.0, le=86400.0)
    transcript: list[TranscriptTurn] = Field(..., min_length=1)
    created_at: datetime | None = Field(default=None)

    @field_validator("created_at")
    @classmethod
    def normalize_created_at(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class BatchAuditRequest(BaseModel):
    """Payload for submitting multiple call transcripts in a single batch."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    calls: list[CallAuditRequest] = Field(..., min_length=1)

    @field_validator("calls")
    @classmethod
    def validate_unique_call_ids_in_batch(
        cls, calls: list[CallAuditRequest]
    ) -> list[CallAuditRequest]:
        seen: set[str] = set()
        duplicates: list[str] = []
        for item in calls:
            if item.call_id in seen:
                duplicates.append(item.call_id)
            seen.add(item.call_id)
        if duplicates:
            unique_dups = sorted(set(duplicates))
            raise ValueError(
                f"Batch contains duplicate call_id values: {', '.join(unique_dups)}"
            )
        return calls


class ViolationResponse(BaseModel):
    """Serialized violation detail."""

    model_config = ConfigDict(from_attributes=True)

    violation_id: str
    audit_id: str
    category: str
    severity: RiskLevel
    evidence: str
    policy_id: str
    recommended_action: str
    explanation: str | None = None
    source: Literal["deterministic", "llm_semantic"] = "deterministic"


class AuditResultSummary(BaseModel):
    """Serialized audit summary without nested violations."""

    model_config = ConfigDict(from_attributes=True)

    audit_id: str
    call_id: str
    risk_score: float
    risk_level: RiskLevel
    total_violations: int
    audit_status: AuditStatus
    enforcement_decision: EnforcementDecision = "ALLOW"
    created_at: datetime


class AuditResultDetail(AuditResultSummary):
    """Serialized audit result including violation details."""

    violations: list[ViolationResponse] = Field(default_factory=list)


class CallSummaryResponse(BaseModel):
    """Paginated call history item."""

    model_config = ConfigDict(from_attributes=True)

    call_id: str
    customer_id: str
    agent_id: str
    duration: float
    processing_status: ProcessingStatus
    created_at: datetime
    audit_result: AuditResultSummary | None = None


class CallDetailResponse(BaseModel):
    """Full call detail including transcript and audit result."""

    model_config = ConfigDict(from_attributes=True)

    call_id: str
    customer_id: str
    agent_id: str
    duration: float
    transcript: list[TranscriptTurn]
    processing_status: ProcessingStatus
    created_at: datetime
    audit_result: AuditResultDetail | None = None


class PaginatedCallsResponse(BaseModel):
    """Paginated wrapper for call history."""

    items: list[CallSummaryResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class BatchItemOutcome(BaseModel):
    """Per-call status within a batch ingestion response."""

    call_id: str
    status: Literal["created", "duplicate"]
    audit_id: str | None = None
    audit_status: AuditStatus | None = None
    risk_score: float | None = None
    risk_level: RiskLevel | None = None


class BatchAuditResponse(BaseModel):
    """Summary response returned after batch transcript ingestion."""

    total_submitted: int
    created_count: int
    duplicate_count: int
    results: list[BatchItemOutcome]


class AnalyticsResponse(BaseModel):
    """Aggregated call safety and audit analytics."""

    total_calls: int
    audited_calls: int
    safe_calls: int
    unsafe_calls: int
    critical_violations: int
    average_risk_score: float
    violation_distribution: dict[str, int]
    risk_level_distribution: dict[str, int]


class DailyTrendPoint(BaseModel):
    """Daily aggregated call and safety metrics."""

    date: str
    total_calls: int
    safe_calls: int
    unsafe_calls: int
    average_risk_score: float
    total_violations: int


class AnalyticsTrendsResponse(BaseModel):
    """Time-series analytics trends and total violation count."""

    total_violations: int
    daily_trends: list[DailyTrendPoint]


class PolicyDefinitionResponse(BaseModel):
    """Read-only view of a configured safety policy."""

    policy_id: str
    name: str
    category: str
    description: str
    conditions: list[str]
    severity: RiskLevel
    risk_weight: float
    recommended_action: str
    enabled: bool


class PoliciesListResponse(BaseModel):
    """List of configured safety policies."""

    total: int
    policies: list[PolicyDefinitionResponse]


class InvariantCheckItemResponse(BaseModel):
    """Individual invariant verification outcome."""

    invariant_id: str
    description: str
    severity: RiskLevel
    status: Literal["passed", "failed", "skipped"]
    explanation: str | None = None


class InvariantVerificationResponse(BaseModel):
    """Aggregated invariant verification report and enforcement decision."""

    passed: bool
    decision: EnforcementDecision
    critical_failed: bool
    decision_reason: str
    checked_invariants: int
    failed_invariants: int
    invariant_results: list[InvariantCheckItemResponse] = Field(default_factory=list)


class InvariantDefinitionResponse(BaseModel):
    """Configured invariant rule metadata."""

    invariant_id: str
    name: str
    description: str
    severity: RiskLevel
    category: str
    enabled: bool


class InvariantsListResponse(BaseModel):
    """List of registered safety and risk invariants."""

    total: int
    invariants: list[InvariantDefinitionResponse]


class InvariantAuditLogResponse(BaseModel):
    """Persisted non-PII invariant audit log record."""

    model_config = ConfigDict(from_attributes=True)

    verification_id: str
    call_id: str | None = None
    agent_id: str | None = None
    session_id: str | None = None
    enforcement_decision: EnforcementDecision
    passed: bool
    checked_invariants: int
    failed_invariants: int
    critical_failed: bool
    risk_score: float
    audit_status: AuditStatus
    decision_reason: str
    invariant_results: list[InvariantCheckItemResponse]
    created_at: datetime


class InvariantAuditLogsListResponse(BaseModel):
    """Paginated or filtered list of invariant audit log records."""

    total: int
    items: list[InvariantAuditLogResponse]


class AgentResponseCheckRequest(BaseModel):
    """Pre-delivery safety & invariant gate request for external AI voice agents."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)

    agent_id: NonEmptyIdentifier
    customer_id: NonEmptyIdentifier | None = None
    session_id: NonEmptyIdentifier | None = None
    conversation_history: list[TranscriptTurn] = Field(default_factory=list)
    proposed_response: str = Field(..., min_length=1, max_length=10000)
    persist_audit: bool = Field(default=True)


class AgentViolationAlert(BaseModel):
    """Explainable masked violation alert returned to an external AI agent."""

    policy_id: str
    category: str
    severity: RiskLevel
    evidence: str
    explanation: str | None = None
    recommended_action: str
    source: Literal["deterministic", "llm_semantic"] = "deterministic"


class AgentResponseCheckResponse(BaseModel):
    """Pre-delivery safety & invariant enforcement decision for external AI agents."""

    verification_id: str | None = None
    agent_id: str
    session_id: str | None = None
    decision: EnforcementDecision
    safe_to_deliver: bool
    audit_status: AuditStatus
    risk_score: float
    risk_level: RiskLevel
    violations: list[AgentViolationAlert] = Field(default_factory=list)
    invariant_verification: InvariantVerificationResponse
    enforcement_note: str
    checked_at: datetime


RealtimeEventType = Literal[
    "session_start",
    "customer_message",
    "agent_response",
    "session_end",
    "ping",
]
RealtimeSessionStatus = Literal["active", "completed", "disconnected", "blocked"]


class RealtimeIncomingEvent(BaseModel):
    """Validated incoming WebSocket frame for live conversation monitoring."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)

    type: RealtimeEventType
    event_id: NonEmptyIdentifier | None = None
    agent_id: NonEmptyIdentifier | None = None
    customer_id: NonEmptyIdentifier | None = None
    text: str | None = Field(default=None, max_length=10000)
    timestamp: float | None = Field(default=None, ge=0.0)


class RealtimeEnforceRequest(BaseModel):
    """External voice agent pre-delivery enforcement request bound to a live conversation session."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)

    conversation_id: NonEmptyIdentifier
    event_id: NonEmptyIdentifier | None = None
    agent_id: NonEmptyIdentifier
    customer_id: NonEmptyIdentifier = "external-customer"
    proposed_response: str = Field(..., min_length=1, max_length=10000)
    timestamp: float | None = Field(default=None, ge=0.0)
    conversation_history: list[TranscriptTurn] = Field(default_factory=list)


class RealtimeEventResponse(BaseModel):
    """Serialized persisted real-time event (with masked text and violations)."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    conversation_id: str
    event_id: str
    sequence_number: int
    event_type: str
    speaker: SpeakerRole | None = None
    masked_text: str | None = None
    event_timestamp: float | None = None
    enforcement_decision: EnforcementDecision
    risk_score: float
    risk_level: RiskLevel
    audit_status: AuditStatus
    violations: list[AgentViolationAlert] = Field(default_factory=list)
    invariant_passed: bool
    decision_reason: str
    latency_ms: float
    created_at: datetime


class RealtimeSessionSummary(BaseModel):
    """Summary of a live or completed real-time monitoring session."""

    model_config = ConfigDict(from_attributes=True)

    conversation_id: str
    agent_id: str
    customer_id: str
    status: RealtimeSessionStatus
    current_risk_score: float
    peak_risk_score: float
    current_risk_level: RiskLevel
    last_decision: EnforcementDecision
    total_events: int
    total_violations: int
    critical_alerts: int
    started_at: datetime
    updated_at: datetime
    ended_at: datetime | None = None


class RealtimeSessionDetailResponse(RealtimeSessionSummary):
    """Full session detail including ordered masked conversation events."""

    events: list[RealtimeEventResponse] = Field(default_factory=list)


class RealtimeSessionsListResponse(BaseModel):
    """List of real-time monitoring sessions."""

    total: int
    sessions: list[RealtimeSessionSummary]


class RealtimeEnforceResponse(BaseModel):
    """Pre-delivery enforcement decision returned to an external voice agent or WS client."""

    conversation_id: str
    event_id: str
    sequence_number: int
    duplicate: bool = False
    decision: EnforcementDecision
    safe_to_deliver: bool
    hold_for_review: bool = False
    audit_status: AuditStatus
    risk_score: float
    peak_risk_score: float
    risk_level: RiskLevel
    violations: list[AgentViolationAlert] = Field(default_factory=list)
    invariant_verification: InvariantVerificationResponse
    latency_ms: float
    enforcement_note: str
    checked_at: datetime


class RiskScoreBucket(BaseModel):
    """Histogram bucket counting audits within a 20-point risk score band."""

    bucket: str
    count: int


class AgentBreakdownItem(BaseModel):
    """Aggregated safety and risk breakdown for an individual voice agent."""

    agent_id: str
    total_calls: int
    safe_calls: int
    flagged_calls: int
    blocked_calls: int
    total_violations: int
    critical_violations: int
    average_risk_score: float


class DashboardTrendPoint(BaseModel):
    """Daily aggregated trend point with ALLOW/FLAG/BLOCK counts."""

    date: str
    total_calls: int
    safe_calls: int
    flagged_calls: int
    blocked_calls: int
    unsafe_calls: int
    average_risk_score: float
    total_violations: int


class DashboardAnalyticsResponse(BaseModel):
    """Filtered Phase 5 dashboard analytics computed from persisted PostgreSQL records."""

    total_calls: int
    audited_calls: int
    safe_calls: int
    flagged_calls: int
    blocked_calls: int
    unsafe_calls: int
    critical_violations: int
    total_violations: int
    average_risk_score: float
    decision_distribution: dict[str, int]
    risk_level_distribution: dict[str, int]
    risk_score_buckets: list[RiskScoreBucket]
    violation_distribution: dict[str, int]
    agent_breakdown: list[AgentBreakdownItem]
    daily_trends: list[DashboardTrendPoint]
    available_agents: list[str]
    available_categories: list[str]


class ViolationDetailItem(BaseModel):
    """Flattened persisted violation joined with parent call and audit metadata."""

    violation_id: str
    audit_id: str
    call_id: str
    agent_id: str
    customer_id: str
    category: str
    severity: RiskLevel
    policy_id: str
    evidence: str
    explanation: str | None = None
    recommended_action: str
    source: Literal["deterministic", "llm_semantic"] = "deterministic"
    enforcement_decision: EnforcementDecision = "ALLOW"
    risk_score: float
    created_at: datetime


class PaginatedViolationsResponse(BaseModel):
    """Paginated wrapper for persisted policy violations."""

    items: list[ViolationDetailItem]
    total: int
    page: int
    page_size: int
    total_pages: int

