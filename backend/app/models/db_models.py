"""SQLAlchemy ORM models for calls, audit results, and violations."""

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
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

    audit_result: Mapped["AuditResult"] = relationship(
        "AuditResult",
        back_populates="violations",
    )
