"""Add enforcement_decision on audit_results and create invariant_audit_logs table.

Revision ID: 0003_invariant_audit_logs
Revises: 0002_violation_explainability
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_invariant_audit_logs"
down_revision: str | Sequence[str] | None = "0002_violation_explainability"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    audit_cols = {c["name"] for c in inspector.get_columns("audit_results")}
    if "enforcement_decision" not in audit_cols:
        op.add_column(
            "audit_results",
            sa.Column(
                "enforcement_decision",
                sa.String(length=16),
                nullable=False,
                server_default="ALLOW",
            ),
        )
        op.create_check_constraint(
            "ck_audit_results_enforcement_decision",
            "audit_results",
            "enforcement_decision IN ('ALLOW', 'FLAG', 'BLOCK')",
        )

    if "invariant_audit_logs" not in inspector.get_table_names():
        op.create_table(
            "invariant_audit_logs",
            sa.Column("verification_id", sa.String(length=64), nullable=False),
            sa.Column("call_id", sa.String(length=128), nullable=True),
            sa.Column("agent_id", sa.String(length=128), nullable=True),
            sa.Column("session_id", sa.String(length=128), nullable=True),
            sa.Column("enforcement_decision", sa.String(length=16), nullable=False),
            sa.Column("passed", sa.Boolean(), nullable=False),
            sa.Column("checked_invariants", sa.Integer(), nullable=False),
            sa.Column("failed_invariants", sa.Integer(), nullable=False),
            sa.Column("critical_failed", sa.Boolean(), nullable=False),
            sa.Column("risk_score", sa.Float(), nullable=False),
            sa.Column("audit_status", sa.String(length=32), nullable=False),
            sa.Column("decision_reason", sa.Text(), nullable=False),
            sa.Column("invariant_results", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint(
                "enforcement_decision IN ('ALLOW', 'FLAG', 'BLOCK')",
                name="ck_invariant_audit_decision",
            ),
            sa.CheckConstraint(
                "risk_score >= 0.0 AND risk_score <= 100.0",
                name="ck_invariant_audit_risk_bounds",
            ),
            sa.PrimaryKeyConstraint("verification_id"),
        )
        op.create_index(
            "ix_inv_audit_decision_created",
            "invariant_audit_logs",
            ["enforcement_decision", "created_at"],
            unique=False,
        )
        op.create_index(
            op.f("ix_invariant_audit_logs_agent_id"),
            "invariant_audit_logs",
            ["agent_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_invariant_audit_logs_call_id"),
            "invariant_audit_logs",
            ["call_id"],
            unique=False,
        )
        op.create_index(
            op.f("ix_invariant_audit_logs_created_at"),
            "invariant_audit_logs",
            ["created_at"],
            unique=False,
        )
        op.create_index(
            op.f("ix_invariant_audit_logs_enforcement_decision"),
            "invariant_audit_logs",
            ["enforcement_decision"],
            unique=False,
        )
        op.create_index(
            op.f("ix_invariant_audit_logs_session_id"),
            "invariant_audit_logs",
            ["session_id"],
            unique=False,
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "invariant_audit_logs" in inspector.get_table_names():
        op.drop_index(op.f("ix_invariant_audit_logs_session_id"), table_name="invariant_audit_logs")
        op.drop_index(op.f("ix_invariant_audit_logs_enforcement_decision"), table_name="invariant_audit_logs")
        op.drop_index(op.f("ix_invariant_audit_logs_created_at"), table_name="invariant_audit_logs")
        op.drop_index(op.f("ix_invariant_audit_logs_call_id"), table_name="invariant_audit_logs")
        op.drop_index(op.f("ix_invariant_audit_logs_agent_id"), table_name="invariant_audit_logs")
        op.drop_index("ix_inv_audit_decision_created", table_name="invariant_audit_logs")
        op.drop_table("invariant_audit_logs")

    audit_cols = {c["name"] for c in inspector.get_columns("audit_results")}
    if "enforcement_decision" in audit_cols:
        op.drop_constraint("ck_audit_results_enforcement_decision", "audit_results", type_="check")
        op.drop_column("audit_results", "enforcement_decision")
