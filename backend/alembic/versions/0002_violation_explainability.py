"""Add explanation and source columns to violations for explainable hybrid alerts.

Revision ID: 0002_violation_explainability
Revises: 0001_initial_schema
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_violation_explainability"
down_revision: str | Sequence[str] | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("violations", sa.Column("explanation", sa.Text(), nullable=True))
    op.add_column(
        "violations",
        sa.Column(
            "source",
            sa.String(length=32),
            nullable=False,
            server_default="deterministic",
        ),
    )


def downgrade() -> None:
    op.drop_column("violations", "source")
    op.drop_column("violations", "explanation")
