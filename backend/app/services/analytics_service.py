"""Service layer for computing aggregated audit and safety analytics."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import case, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.db_models import AuditResult, Call, Violation
from app.models.schemas import (
    AnalyticsResponse,
    AnalyticsTrendsResponse,
    DailyTrendPoint,
)
from app.utils.exceptions import DatabaseOperationError
from app.utils.logger import get_logger

logger = get_logger(__name__)


class AnalyticsService:
    """Computes real-time analytics directly from persisted audit records."""

    def get_analytics(self, db: Session) -> AnalyticsResponse:
        """Calculate call volume, safety breakdown, risk score, and distributions."""
        try:
            total_calls = int(db.scalar(select(func.count(Call.call_id))) or 0)

            audit_agg = db.execute(
                select(
                    func.count(AuditResult.audit_id).label("audited_calls"),
                    func.coalesce(
                        func.sum(case((AuditResult.audit_status == "safe", 1), else_=0)),
                        0,
                    ).label("safe_calls"),
                    func.coalesce(
                        func.sum(case((AuditResult.audit_status == "unsafe", 1), else_=0)),
                        0,
                    ).label("unsafe_calls"),
                    func.coalesce(func.avg(AuditResult.risk_score), 0.0).label("avg_risk_score"),
                )
            ).one()

            critical_violations = int(
                db.scalar(
                    select(func.count(Violation.violation_id)).where(
                        Violation.severity == "critical"
                    )
                )
                or 0
            )

            violation_rows = db.execute(
                select(Violation.category, func.count(Violation.violation_id))
                .group_by(Violation.category)
                .order_by(func.count(Violation.violation_id).desc(), Violation.category.asc())
            ).all()
            violation_distribution = {str(cat): int(cnt) for cat, cnt in violation_rows}

            risk_level_distribution: dict[str, int] = {
                "low": 0,
                "medium": 0,
                "high": 0,
                "critical": 0,
            }
            risk_rows = db.execute(
                select(AuditResult.risk_level, func.count(AuditResult.audit_id)).group_by(
                    AuditResult.risk_level
                )
            ).all()
            for level, cnt in risk_rows:
                risk_level_distribution[str(level)] = int(cnt)
        except SQLAlchemyError as exc:
            logger.error("Database error computing analytics", extra={"error": str(exc)})
            raise DatabaseOperationError("Failed to compute analytics.") from exc

        return AnalyticsResponse(
            total_calls=total_calls,
            audited_calls=int(audit_agg.audited_calls or 0),
            safe_calls=int(audit_agg.safe_calls or 0),
            unsafe_calls=int(audit_agg.unsafe_calls or 0),
            critical_violations=critical_violations,
            average_risk_score=round(float(audit_agg.avg_risk_score or 0.0), 2),
            violation_distribution=violation_distribution,
            risk_level_distribution=risk_level_distribution,
        )

    def get_trends(self, db: Session, *, days: int = 30) -> AnalyticsTrendsResponse:
        """Compute daily call volume and risk trends across PostgreSQL and SQLite."""
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        dialect_name = db.bind.dialect.name if db.bind is not None else ""
        if dialect_name == "postgresql":
            day_expr = func.to_char(func.timezone("UTC", Call.created_at), "YYYY-MM-DD")
        else:
            day_expr = func.date(Call.created_at)

        try:
            total_violations = int(
                db.scalar(select(func.count(Violation.violation_id))) or 0
            )

            rows = db.execute(
                select(
                    day_expr.label("day"),
                    func.count(Call.call_id).label("total_calls"),
                    func.coalesce(
                        func.sum(case((AuditResult.audit_status == "safe", 1), else_=0)),
                        0,
                    ).label("safe_calls"),
                    func.coalesce(
                        func.sum(case((AuditResult.audit_status == "unsafe", 1), else_=0)),
                        0,
                    ).label("unsafe_calls"),
                    func.coalesce(func.avg(AuditResult.risk_score), 0.0).label("avg_risk_score"),
                    func.coalesce(func.sum(AuditResult.total_violations), 0).label(
                        "total_violations"
                    ),
                )
                .select_from(Call)
                .outerjoin(AuditResult, Call.call_id == AuditResult.call_id)
                .where(Call.created_at >= cutoff)
                .group_by(day_expr)
                .order_by(day_expr.asc())
            ).all()
        except SQLAlchemyError as exc:
            logger.error("Database error computing analytics trends", extra={"error": str(exc)})
            raise DatabaseOperationError("Failed to compute analytics trends.") from exc

        trends = [
            DailyTrendPoint(
                date=str(row.day),
                total_calls=int(row.total_calls or 0),
                safe_calls=int(row.safe_calls or 0),
                unsafe_calls=int(row.unsafe_calls or 0),
                average_risk_score=round(float(row.avg_risk_score or 0.0), 2),
                total_violations=int(row.total_violations or 0),
            )
            for row in rows
            if row.day is not None
        ]
        return AnalyticsTrendsResponse(
            total_violations=total_violations,
            daily_trends=trends,
        )
