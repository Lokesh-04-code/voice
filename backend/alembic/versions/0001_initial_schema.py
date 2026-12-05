"""Initial VoiceGuard AI schema for calls, audit_results, and violations.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial_schema"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "calls",
        sa.Column("call_id", sa.String(length=128), nullable=False),
        sa.Column("customer_id", sa.String(length=128), nullable=False),
        sa.Column("agent_id", sa.String(length=128), nullable=False),
        sa.Column("duration", sa.Float(), nullable=False),
        sa.Column("transcript", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("processing_status", sa.String(length=32), nullable=False),
        sa.CheckConstraint("duration > 0", name="ck_calls_duration_positive"),
        sa.CheckConstraint(
            "processing_status IN ('pending', 'audited', 'failed')",
            name="ck_calls_processing_status",
        ),
        sa.PrimaryKeyConstraint("call_id"),
    )
    op.create_index("ix_calls_agent_created", "calls", ["agent_id", "created_at"], unique=False)
    op.create_index(op.f("ix_calls_agent_id"), "calls", ["agent_id"], unique=False)
    op.create_index(op.f("ix_calls_call_id"), "calls", ["call_id"], unique=False)
    op.create_index(op.f("ix_calls_created_at"), "calls", ["created_at"], unique=False)
    op.create_index(op.f("ix_calls_customer_id"), "calls", ["customer_id"], unique=False)
    op.create_index(op.f("ix_calls_processing_status"), "calls", ["processing_status"], unique=False)

    op.create_table(
        "audit_results",
        sa.Column("audit_id", sa.String(length=64), nullable=False),
        sa.Column("call_id", sa.String(length=128), nullable=False),
        sa.Column("risk_score", sa.Float(), nullable=False),
        sa.Column("risk_level", sa.String(length=16), nullable=False),
        sa.Column("total_violations", sa.Integer(), nullable=False),
        sa.Column("audit_status", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "risk_score >= 0.0 AND risk_score <= 100.0",
            name="ck_audit_results_risk_score_range",
        ),
        sa.CheckConstraint(
            "risk_level IN ('low', 'medium', 'high', 'critical')",
            name="ck_audit_results_risk_level",
        ),
        sa.CheckConstraint(
            "total_violations >= 0",
            name="ck_audit_results_total_violations_nonneg",
        ),
        sa.CheckConstraint(
            "audit_status IN ('safe', 'unsafe', 'pending')",
            name="ck_audit_results_audit_status",
        ),
        sa.ForeignKeyConstraint(["call_id"], ["calls.call_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("audit_id"),
        sa.UniqueConstraint("call_id"),
    )
    op.create_index(
        "ix_audit_results_risk_created",
        "audit_results",
        ["risk_level", "created_at"],
        unique=False,
    )
    op.create_index(op.f("ix_audit_results_audit_status"), "audit_results", ["audit_status"], unique=False)
    op.create_index(op.f("ix_audit_results_call_id"), "audit_results", ["call_id"], unique=True)
    op.create_index(op.f("ix_audit_results_created_at"), "audit_results", ["created_at"], unique=False)
    op.create_index(op.f("ix_audit_results_risk_level"), "audit_results", ["risk_level"], unique=False)

    op.create_table(
        "violations",
        sa.Column("violation_id", sa.String(length=64), nullable=False),
        sa.Column("audit_id", sa.String(length=64), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("evidence", sa.Text(), nullable=False),
        sa.Column("policy_id", sa.String(length=64), nullable=False),
        sa.Column("recommended_action", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "severity IN ('low', 'medium', 'high', 'critical')",
            name="ck_violations_severity",
        ),
        sa.ForeignKeyConstraint(["audit_id"], ["audit_results.audit_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("violation_id"),
    )
    op.create_index(
        "ix_violations_audit_severity",
        "violations",
        ["audit_id", "severity"],
        unique=False,
    )
    op.create_index(op.f("ix_violations_audit_id"), "violations", ["audit_id"], unique=False)
    op.create_index(op.f("ix_violations_category"), "violations", ["category"], unique=False)
    op.create_index(op.f("ix_violations_policy_id"), "violations", ["policy_id"], unique=False)
    op.create_index(op.f("ix_violations_severity"), "violations", ["severity"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_violations_severity"), table_name="violations")
    op.drop_index(op.f("ix_violations_policy_id"), table_name="violations")
    op.drop_index(op.f("ix_violations_category"), table_name="violations")
    op.drop_index(op.f("ix_violations_audit_id"), table_name="violations")
    op.drop_index("ix_violations_audit_severity", table_name="violations")
    op.drop_table("violations")

    op.drop_index(op.f("ix_audit_results_risk_level"), table_name="audit_results")
    op.drop_index(op.f("ix_audit_results_created_at"), table_name="audit_results")
    op.drop_index(op.f("ix_audit_results_call_id"), table_name="audit_results")
    op.drop_index(op.f("ix_audit_results_audit_status"), table_name="audit_results")
    op.drop_index("ix_audit_results_risk_created", table_name="audit_results")
    op.drop_table("audit_results")

    op.drop_index(op.f("ix_calls_processing_status"), table_name="calls")
    op.drop_index(op.f("ix_calls_customer_id"), table_name="calls")
    op.drop_index(op.f("ix_calls_created_at"), table_name="calls")
    op.drop_index(op.f("ix_calls_call_id"), table_name="calls")
    op.drop_index(op.f("ix_calls_agent_id"), table_name="calls")
    op.drop_index("ix_calls_agent_created", table_name="calls")
    op.drop_table("calls")
