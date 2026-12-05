"""Shared query filter helpers for calls and audit reports."""

from dataclasses import dataclass
from datetime import datetime, time, timezone

from sqlalchemy import Select, select
from sqlalchemy.orm import joinedload, selectinload

from app.models.db_models import AuditResult, Call, Violation
from app.models.schemas import EnforcementDecision, RiskLevel


@dataclass(frozen=True)
class CallFilterParams:
    """Filter criteria applicable to call listings, analytics, and CSV exports."""

    risk_level: RiskLevel | None = None
    agent_id: str | None = None
    search: str | None = None
    start_date: datetime | None = None
    end_date: datetime | None = None
    category: str | None = None
    decision: EnforcementDecision | None = None


def parse_date_bound(raw: str | None, *, is_end: bool = False) -> datetime | None:
    """Parse an ISO-8601 date or datetime query parameter into UTC datetime."""
    if raw is None:
        return None

    value = raw.strip()
    if not value:
        return None

    # Date-only format (YYYY-MM-DD)
    if len(value) == 10 and "T" not in value and " " not in value:
        parsed_date = datetime.strptime(value, "%Y-%m-%d").date()
        bound_time = time.max if is_end else time.min
        return datetime.combine(parsed_date, bound_time, tzinfo=timezone.utc)

    normalized = value.replace("Z", "+00:00")
    parsed_dt = datetime.fromisoformat(normalized)
    if parsed_dt.tzinfo is None:
        return parsed_dt.replace(tzinfo=timezone.utc)
    return parsed_dt.astimezone(timezone.utc)


def build_filtered_calls_query(
    filters: CallFilterParams,
    *,
    include_violations: bool = False,
) -> Select[tuple[Call]]:
    """Build a SQLAlchemy Select query for Call joined with optional AuditResult filters."""
    stmt = select(Call).options(joinedload(Call.audit_result))

    if include_violations:
        stmt = stmt.options(
            joinedload(Call.audit_result).selectinload(AuditResult.violations)
        )

    joined_audit = False
    if filters.risk_level is not None or filters.decision is not None or filters.category is not None:
        stmt = stmt.join(Call.audit_result)
        joined_audit = True

    if filters.risk_level is not None:
        stmt = stmt.where(AuditResult.risk_level == filters.risk_level)

    if filters.decision is not None:
        stmt = stmt.where(AuditResult.enforcement_decision == filters.decision)

    if filters.category is not None and joined_audit:
        stmt = stmt.where(AuditResult.violations.any(Violation.category == filters.category))

    if filters.agent_id is not None:
        stmt = stmt.where(Call.agent_id == filters.agent_id)

    if filters.search is not None:
        stmt = stmt.where(Call.call_id.ilike(f"%{filters.search}%"))

    if filters.start_date is not None:
        stmt = stmt.where(Call.created_at >= filters.start_date)

    if filters.end_date is not None:
        stmt = stmt.where(Call.created_at <= filters.end_date)

    return stmt.order_by(Call.created_at.desc(), Call.call_id.asc())
