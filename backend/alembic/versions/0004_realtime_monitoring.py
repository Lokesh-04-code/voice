"""Add realtime_sessions and realtime_events tables for Phase 4 monitoring.

Revision ID: 0004_realtime_monitoring
Revises: 0003_invariant_audit_logs
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_realtime_monitoring"
down_revision: str | Sequence[str] | None = "0003_invariant_audit_logs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "realtime_sessions" not in tables:
        op.create_table(
            "realtime_sessions",
            sa.Column("conversation_id", sa.String(length=128), nullable=False),
            sa.Column("agent_id", sa.String(length=128), nullable=False),
            sa.Column("customer_id", sa.String(length=128), nullable=False),
            sa.Column("status", sa.String(length=32), nullable=False),
            sa.Column("current_risk_score", sa.Float(), nullable=False),
            sa.Column("peak_risk_score", sa.Float(), nullable=False),
            sa.Column("current_risk_level", sa.String(length=16), nullable=False),
            sa.Column("last_decision", sa.String(length=16), nullable=False),
            sa.Column("total_events", sa.Integer(), nullable=False),
            sa.Column("total_violations", sa.Integer(), nullable=False),
            sa.Column("critical_alerts", sa.Integer(), nullable=False),
            sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
            sa.CheckConstraint(
                "status IN ('active', 'completed', 'disconnected', 'blocked')",
                name="ck_realtime_sessions_status",
            ),
            sa.CheckConstraint(
                "current_risk_score >= 0.0 AND current_risk_score <= 100.0",
                name="ck_realtime_sessions_curr_risk",
            ),
            sa.CheckConstraint(
                "peak_risk_score >= 0.0 AND peak_risk_score <= 100.0",
                name="ck_realtime_sessions_peak_risk",
            ),
            sa.CheckConstraint(
                "current_risk_level IN ('low', 'medium', 'high', 'critical')",
                name="ck_realtime_sessions_risk_level",
            ),
            sa.CheckConstraint(
                "last_decision IN ('ALLOW', 'FLAG', 'BLOCK')",
                name="ck_realtime_sessions_last_decision",
            ),
            sa.PrimaryKeyConstraint("conversation_id"),
        )
        op.create_index(
            "ix_realtime_sessions_status_updated",
            "realtime_sessions",
            ["status", "updated_at"],
            unique=False,
        )
        op.create_index(op.f("ix_realtime_sessions_agent_id"), "realtime_sessions", ["agent_id"], unique=False)
        op.create_index(op.f("ix_realtime_sessions_customer_id"), "realtime_sessions", ["customer_id"], unique=False)
        op.create_index(op.f("ix_realtime_sessions_started_at"), "realtime_sessions", ["started_at"], unique=False)
        op.create_index(op.f("ix_realtime_sessions_status"), "realtime_sessions", ["status"], unique=False)

    if "realtime_events" not in tables:
        op.create_table(
            "realtime_events",
            sa.Column("id", sa.String(length=64), nullable=False),
            sa.Column("conversation_id", sa.String(length=128), nullable=False),
            sa.Column("event_id", sa.String(length=128), nullable=False),
            sa.Column("sequence_number", sa.Integer(), nullable=False),
            sa.Column("event_type", sa.String(length=32), nullable=False),
            sa.Column("speaker", sa.String(length=16), nullable=True),
            sa.Column("masked_text", sa.Text(), nullable=True),
            sa.Column("event_timestamp", sa.Float(), nullable=True),
            sa.Column("enforcement_decision", sa.String(length=16), nullable=False),
            sa.Column("risk_score", sa.Float(), nullable=False),
            sa.Column("risk_level", sa.String(length=16), nullable=False),
            sa.Column("audit_status", sa.String(length=32), nullable=False),
            sa.Column("violations", sa.JSON(), nullable=False),
            sa.Column("invariant_passed", sa.Boolean(), nullable=False),
            sa.Column("decision_reason", sa.Text(), nullable=False),
            sa.Column("latency_ms", sa.Float(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint(
                "event_type IN ('session_start', 'customer_message', 'agent_response', 'session_end')",
                name="ck_realtime_events_type",
            ),
            sa.CheckConstraint(
                "speaker IS NULL OR speaker IN ('customer', 'agent')",
                name="ck_realtime_events_speaker",
            ),
            sa.CheckConstraint(
                "enforcement_decision IN ('ALLOW', 'FLAG', 'BLOCK')",
                name="ck_realtime_events_decision",
            ),
            sa.CheckConstraint(
                "risk_score >= 0.0 AND risk_score <= 100.0",
                name="ck_realtime_events_risk_bounds",
            ),
            sa.ForeignKeyConstraint(
                ["conversation_id"],
                ["realtime_sessions.conversation_id"],
                ondelete="CASCADE",
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "conversation_id",
                "event_id",
                name="uq_realtime_event_conv_event_id",
            ),
        )
        op.create_index(
            "ix_realtime_events_conv_seq",
            "realtime_events",
            ["conversation_id", "sequence_number"],
            unique=False,
        )
        op.create_index(op.f("ix_realtime_events_conversation_id"), "realtime_events", ["conversation_id"], unique=False)
        op.create_index(op.f("ix_realtime_events_created_at"), "realtime_events", ["created_at"], unique=False)
        op.create_index(op.f("ix_realtime_events_event_type"), "realtime_events", ["event_type"], unique=False)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "realtime_events" in tables:
        op.drop_index(op.f("ix_realtime_events_event_type"), table_name="realtime_events")
        op.drop_index(op.f("ix_realtime_events_created_at"), table_name="realtime_events")
        op.drop_index(op.f("ix_realtime_events_conversation_id"), table_name="realtime_events")
        op.drop_index("ix_realtime_events_conv_seq", table_name="realtime_events")
        op.drop_table("realtime_events")

    if "realtime_sessions" in tables:
        op.drop_index(op.f("ix_realtime_sessions_status"), table_name="realtime_sessions")
        op.drop_index(op.f("ix_realtime_sessions_started_at"), table_name="realtime_sessions")
        op.drop_index(op.f("ix_realtime_sessions_customer_id"), table_name="realtime_sessions")
        op.drop_index(op.f("ix_realtime_sessions_agent_id"), table_name="realtime_sessions")
        op.drop_index("ix_realtime_sessions_status_updated", table_name="realtime_sessions")
        op.drop_table("realtime_sessions")
