"""SQLAlchemy ORM models for calls, audit results, violations, invariant logs, and realtime sessions."""

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Call(Base):
    """Persisted voice agent call metadata and structured transcript."""

    __tablename__ = "calls"
    __table_args__ = (
        CheckConstraint("duration > 0", name="ck_calls_duration_positive"),
        CheckConstraint(
            "processing_status IN ('pending', 'audited', 'failed')",
            name="ck_calls_processing_status",
        ),
        Index("ix_calls_agent_created", "agent_id", "created_at"),
    )

    call_id: Mapped[str] = mapped_column(String(128), primary_key=True, index=True)
    customer_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    agent_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    duration: Mapped[float] = mapped_column(Float, nullable=False)
    transcript: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        index=True,
    )
    processing_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="audited",
        index=True,
    )

    audit_result: Mapped["AuditResult | None"] = relationship(
        "AuditResult",
        back_populates="call",
        uselist=False,
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class AuditResult(Base):
    """Aggregated audit outcome for a single ingested call."""

    __tablename__ = "audit_results"
    __table_args__ = (
        CheckConstraint(
            "risk_score >= 0.0 AND risk_score <= 100.0",
            name="ck_audit_results_risk_score_range",
        ),
        CheckConstraint(
            "risk_level IN ('low', 'medium', 'high', 'critical')",
            name="ck_audit_results_risk_level",
        ),
        CheckConstraint(
            "total_violations >= 0",
            name="ck_audit_results_total_violations_nonneg",
        ),
        CheckConstraint(
            "audit_status IN ('safe', 'unsafe', 'pending')",
            name="ck_audit_results_audit_status",
        ),
        CheckConstraint(
            "enforcement_decision IN ('ALLOW', 'FLAG', 'BLOCK')",
            name="ck_audit_results_enforcement_decision",
        ),
        Index("ix_audit_results_risk_created", "risk_level", "created_at"),
    )

    audit_id: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    call_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey("calls.call_id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    risk_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    risk_level: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="low",
        index=True,
    )
    total_violations: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    audit_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="safe",
        index=True,
    )
    enforcement_decision: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="ALLOW",
        server_default="ALLOW",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        index=True,
    )

    call: Mapped["Call"] = relationship("Call", back_populates="audit_result")
    violations: Mapped[list["Violation"]] = relationship(
        "Violation",
        back_populates="audit_result",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class Violation(Base):
    """Individual policy or safety violation recorded under an audit."""

    __tablename__ = "violations"
    __table_args__ = (
        CheckConstraint(
            "severity IN ('low', 'medium', 'high', 'critical')",
            name="ck_violations_severity",
        ),
        Index("ix_violations_audit_severity", "audit_id", "severity"),
    )

    violation_id: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    audit_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("audit_results.audit_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    evidence: Mapped[str] = mapped_column(Text, nullable=False)
    policy_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    recommended_action: Mapped[str] = mapped_column(Text, nullable=False)
    explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="deterministic",
        server_default="deterministic",
    )

    audit_result: Mapped["AuditResult"] = relationship(
        "AuditResult",
        back_populates="violations",
    )


class InvariantAuditLog(Base):
    """Non-PII audit trail recording invariant checks and enforcement decisions."""

    __tablename__ = "invariant_audit_logs"
    __table_args__ = (
        CheckConstraint(
            "enforcement_decision IN ('ALLOW', 'FLAG', 'BLOCK')",
            name="ck_invariant_audit_decision",
        ),
        CheckConstraint(
            "risk_score >= 0.0 AND risk_score <= 100.0",
            name="ck_invariant_audit_risk_bounds",
        ),
        Index("ix_inv_audit_decision_created", "enforcement_decision", "created_at"),
    )

    verification_id: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    call_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    agent_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    session_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    enforcement_decision: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    checked_invariants: Mapped[int] = mapped_column(Integer, nullable=False)
    failed_invariants: Mapped[int] = mapped_column(Integer, nullable=False)
    critical_failed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    risk_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    audit_status: Mapped[str] = mapped_column(String(32), nullable=False)
    decision_reason: Mapped[str] = mapped_column(Text, nullable=False)
    invariant_results: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        index=True,
    )


class RealtimeSession(Base):
    """Persisted real-time AI voice agent monitoring session state and risk summary."""

    __tablename__ = "realtime_sessions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('active', 'completed', 'disconnected', 'blocked')",
            name="ck_realtime_sessions_status",
        ),
        CheckConstraint(
            "current_risk_score >= 0.0 AND current_risk_score <= 100.0",
            name="ck_realtime_sessions_curr_risk",
        ),
        CheckConstraint(
            "peak_risk_score >= 0.0 AND peak_risk_score <= 100.0",
            name="ck_realtime_sessions_peak_risk",
        ),
        CheckConstraint(
            "current_risk_level IN ('low', 'medium', 'high', 'critical')",
            name="ck_realtime_sessions_risk_level",
        ),
        CheckConstraint(
            "last_decision IN ('ALLOW', 'FLAG', 'BLOCK')",
            name="ck_realtime_sessions_last_decision",
        ),
        Index("ix_realtime_sessions_status_updated", "status", "updated_at"),
    )

    conversation_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    agent_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    customer_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active", index=True)
    current_risk_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    peak_risk_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    current_risk_level: Mapped[str] = mapped_column(String(16), nullable=False, default="low")
    last_decision: Mapped[str] = mapped_column(String(16), nullable=False, default="ALLOW")
    total_events: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_violations: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    critical_alerts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        index=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    events: Mapped[list["RealtimeEvent"]] = relationship(
        "RealtimeEvent",
        back_populates="session",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="RealtimeEvent.sequence_number",
    )


class RealtimeEvent(Base):
    """Ordered, deduplicated real-time conversation event with masked text and enforcement outcome."""

    __tablename__ = "realtime_events"
    __table_args__ = (
        UniqueConstraint(
            "conversation_id",
            "event_id",
            name="uq_realtime_event_conv_event_id",
        ),
        CheckConstraint(
            "event_type IN ('session_start', 'customer_message', 'agent_response', 'session_end')",
            name="ck_realtime_events_type",
        ),
        CheckConstraint(
            "speaker IS NULL OR speaker IN ('customer', 'agent')",
            name="ck_realtime_events_speaker",
        ),
        CheckConstraint(
            "enforcement_decision IN ('ALLOW', 'FLAG', 'BLOCK')",
            name="ck_realtime_events_decision",
        ),
        CheckConstraint(
            "risk_score >= 0.0 AND risk_score <= 100.0",
            name="ck_realtime_events_risk_bounds",
        ),
        Index("ix_realtime_events_conv_seq", "conversation_id", "sequence_number"),
    )

    id: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    conversation_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey("realtime_sessions.conversation_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    event_id: Mapped[str] = mapped_column(String(128), nullable=False)
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    speaker: Mapped[str | None] = mapped_column(String(16), nullable=True)
    masked_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    event_timestamp: Mapped[float | None] = mapped_column(Float, nullable=True)
    enforcement_decision: Mapped[str] = mapped_column(String(16), nullable=False, default="ALLOW")
    risk_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    risk_level: Mapped[str] = mapped_column(String(16), nullable=False, default="low")
    audit_status: Mapped[str] = mapped_column(String(32), nullable=False, default="safe")
    violations: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    invariant_passed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    decision_reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    latency_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        index=True,
    )

    session: Mapped["RealtimeSession"] = relationship("RealtimeSession", back_populates="events")
