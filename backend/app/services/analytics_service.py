"""Service layer for computing aggregated audit and safety analytics."""

from datetime import datetime, timedelta, timezone
import math

from sqlalchemy import Select, case, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.db_models import AuditResult, Call, Violation
from app.models.schemas import (
    AgentBreakdownItem,
    AnalyticsResponse,
    AnalyticsTrendsResponse,
    DailyTrendPoint,
    DashboardAnalyticsResponse,
    DashboardTrendPoint,
    PaginatedViolationsResponse,
    RiskScoreBucket,
    ViolationDetailItem,
)
from app.services.filters import CallFilterParams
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

    @staticmethod
    def _day_expr(db: Session):
        dialect_name = db.bind.dialect.name if db.bind is not None else ""
        if dialect_name == "postgresql":
            return func.to_char(func.timezone("UTC", Call.created_at), "YYYY-MM-DD")
        return func.date(Call.created_at)

    @staticmethod
    def _call_conditions(filters: CallFilterParams, *, include_category: bool = True) -> list:
        conditions = []
        if filters.agent_id is not None:
            conditions.append(Call.agent_id == filters.agent_id)
        if filters.search is not None:
            conditions.append(Call.call_id.ilike(f"%{filters.search}%"))
        if filters.start_date is not None:
            conditions.append(Call.created_at >= filters.start_date)
        if filters.end_date is not None:
            conditions.append(Call.created_at <= filters.end_date)
        if filters.risk_level is not None:
            conditions.append(AuditResult.risk_level == filters.risk_level)
        if filters.decision is not None:
            conditions.append(AuditResult.enforcement_decision == filters.decision)
        if include_category and filters.category is not None:
            conditions.append(AuditResult.violations.any(Violation.category == filters.category))
        return conditions

    @staticmethod
    def _violation_conditions(filters: CallFilterParams) -> list:
        conditions = []
        if filters.agent_id is not None:
            conditions.append(Call.agent_id == filters.agent_id)
        if filters.search is not None:
            term = f"%{filters.search}%"
            conditions.append(
                Call.call_id.ilike(term)
                | Violation.policy_id.ilike(term)
                | Violation.category.ilike(term)
            )
        if filters.start_date is not None:
            conditions.append(Call.created_at >= filters.start_date)
        if filters.end_date is not None:
            conditions.append(Call.created_at <= filters.end_date)
        if filters.risk_level is not None:
            conditions.append(Violation.severity == filters.risk_level)
        if filters.category is not None:
            conditions.append(Violation.category == filters.category)
        if filters.decision is not None:
            conditions.append(AuditResult.enforcement_decision == filters.decision)
        return conditions

    def get_dashboard_analytics(
        self,
        db: Session,
        *,
        filters: CallFilterParams,
        days: int = 30,
    ) -> DashboardAnalyticsResponse:
        """Compute filtered dashboard metrics, agent breakdown, score histogram, and trends."""
        call_conds = self._call_conditions(filters, include_category=True)
        viol_conds = self._violation_conditions(filters)
        day_expr = self._day_expr(db)

        try:
            call_base = select(Call.call_id).select_from(Call).outerjoin(
                AuditResult, Call.call_id == AuditResult.call_id
            )
            if call_conds:
                call_base = call_base.where(*call_conds)

            total_calls = int(
                db.scalar(select(func.count()).select_from(call_base.subquery())) or 0
            )

            audit_stmt = (
                select(
                    func.count(AuditResult.audit_id).label("audited_calls"),
                    func.coalesce(
                        func.sum(case((AuditResult.audit_status == "safe", 1), else_=0)), 0
                    ).label("safe_calls"),
                    func.coalesce(
                        func.sum(case((AuditResult.audit_status == "unsafe", 1), else_=0)), 0
                    ).label("unsafe_calls"),
                    func.coalesce(
                        func.sum(case((AuditResult.enforcement_decision == "FLAG", 1), else_=0)), 0
                    ).label("flagged_calls"),
                    func.coalesce(
                        func.sum(case((AuditResult.enforcement_decision == "BLOCK", 1), else_=0)), 0
                    ).label("blocked_calls"),
                    func.coalesce(
                        func.sum(case((AuditResult.enforcement_decision == "ALLOW", 1), else_=0)), 0
                    ).label("allow_calls"),
                    func.coalesce(func.avg(AuditResult.risk_score), 0.0).label("avg_risk_score"),
                    func.coalesce(func.sum(case((AuditResult.risk_score < 20.0, 1), else_=0)), 0).label("b0_20"),
                    func.coalesce(
                        func.sum(case(((AuditResult.risk_score >= 20.0) & (AuditResult.risk_score < 40.0), 1), else_=0)),
                        0,
                    ).label("b20_40"),
                    func.coalesce(
                        func.sum(case(((AuditResult.risk_score >= 40.0) & (AuditResult.risk_score < 60.0), 1), else_=0)),
                        0,
                    ).label("b40_60"),
                    func.coalesce(
                        func.sum(case(((AuditResult.risk_score >= 60.0) & (AuditResult.risk_score < 80.0), 1), else_=0)),
                        0,
                    ).label("b60_80"),
                    func.coalesce(func.sum(case((AuditResult.risk_score >= 80.0, 1), else_=0)), 0).label("b80_100"),
                )
                .select_from(Call)
                .join(AuditResult, Call.call_id == AuditResult.call_id)
            )
            if call_conds:
                audit_stmt = audit_stmt.where(*call_conds)
            agg = db.execute(audit_stmt).one()

            risk_level_distribution = {"low": 0, "medium": 0, "high": 0, "critical": 0}
            risk_stmt = (
                select(AuditResult.risk_level, func.count(AuditResult.audit_id))
                .select_from(Call)
                .join(AuditResult, Call.call_id == AuditResult.call_id)
            )
            if call_conds:
                risk_stmt = risk_stmt.where(*call_conds)
            for lvl, cnt in db.execute(risk_stmt.group_by(AuditResult.risk_level)).all():
                risk_level_distribution[str(lvl)] = int(cnt)

            viol_cat_stmt = (
                select(Violation.category, func.count(Violation.violation_id))
                .select_from(Violation)
                .join(AuditResult, Violation.audit_id == AuditResult.audit_id)
                .join(Call, AuditResult.call_id == Call.call_id)
            )
            if viol_conds:
                viol_cat_stmt = viol_cat_stmt.where(*viol_conds)
            viol_rows = db.execute(
                viol_cat_stmt.group_by(Violation.category).order_by(
                    func.count(Violation.violation_id).desc(), Violation.category.asc()
                )
            ).all()
            violation_distribution = {str(cat): int(cnt) for cat, cnt in viol_rows}
            total_violations = sum(violation_distribution.values())

            crit_stmt = (
                select(func.count(Violation.violation_id))
                .select_from(Violation)
                .join(AuditResult, Violation.audit_id == AuditResult.audit_id)
                .join(Call, AuditResult.call_id == Call.call_id)
                .where(Violation.severity == "critical")
            )
            if viol_conds:
                crit_stmt = crit_stmt.where(*viol_conds)
            critical_violations = int(db.scalar(crit_stmt) or 0)

            # Agent-wise comparison metrics
            agent_stmt = (
                select(
                    Call.agent_id,
                    func.count(Call.call_id).label("total_calls"),
                    func.coalesce(func.sum(case((AuditResult.audit_status == "safe", 1), else_=0)), 0).label("safe_calls"),
                    func.coalesce(func.sum(case((AuditResult.enforcement_decision == "FLAG", 1), else_=0)), 0).label("flagged_calls"),
                    func.coalesce(func.sum(case((AuditResult.enforcement_decision == "BLOCK", 1), else_=0)), 0).label("blocked_calls"),
                    func.coalesce(func.sum(AuditResult.total_violations), 0).label("total_violations"),
                    func.coalesce(func.avg(AuditResult.risk_score), 0.0).label("avg_risk_score"),
                )
                .select_from(Call)
                .outerjoin(AuditResult, Call.call_id == AuditResult.call_id)
            )
            if call_conds:
                agent_stmt = agent_stmt.where(*call_conds)
            agent_rows = db.execute(
                agent_stmt.group_by(Call.agent_id)
                .order_by(func.count(Call.call_id).desc(), Call.agent_id.asc())
                .limit(20)
            ).all()

            agent_crit_stmt = (
                select(Call.agent_id, func.count(Violation.violation_id))
                .select_from(Violation)
                .join(AuditResult, Violation.audit_id == AuditResult.audit_id)
                .join(Call, AuditResult.call_id == Call.call_id)
                .where(Violation.severity == "critical")
            )
            if viol_conds:
                agent_crit_stmt = agent_crit_stmt.where(*viol_conds)
            agent_crit_map = {
                str(aid): int(cnt)
                for aid, cnt in db.execute(agent_crit_stmt.group_by(Call.agent_id)).all()
            }

            agent_breakdown = [
                AgentBreakdownItem(
                    agent_id=str(row.agent_id),
                    total_calls=int(row.total_calls or 0),
                    safe_calls=int(row.safe_calls or 0),
                    flagged_calls=int(row.flagged_calls or 0),
                    blocked_calls=int(row.blocked_calls or 0),
                    total_violations=int(row.total_violations or 0),
                    critical_violations=agent_crit_map.get(str(row.agent_id), 0),
                    average_risk_score=round(float(row.avg_risk_score or 0.0), 2),
                )
                for row in agent_rows
            ]

            # Daily trend series respecting filters & lookback
            trend_conds = list(call_conds)
            if filters.start_date is None:
                cutoff = datetime.now(timezone.utc) - timedelta(days=days)
                trend_conds.append(Call.created_at >= cutoff)
            trend_stmt = (
                select(
                    day_expr.label("day"),
                    func.count(Call.call_id).label("total_calls"),
                    func.coalesce(func.sum(case((AuditResult.audit_status == "safe", 1), else_=0)), 0).label("safe_calls"),
                    func.coalesce(func.sum(case((AuditResult.enforcement_decision == "FLAG", 1), else_=0)), 0).label("flagged_calls"),
                    func.coalesce(func.sum(case((AuditResult.enforcement_decision == "BLOCK", 1), else_=0)), 0).label("blocked_calls"),
                    func.coalesce(func.sum(case((AuditResult.audit_status == "unsafe", 1), else_=0)), 0).label("unsafe_calls"),
                    func.coalesce(func.avg(AuditResult.risk_score), 0.0).label("avg_risk_score"),
                    func.coalesce(func.sum(AuditResult.total_violations), 0).label("total_violations"),
                )
                .select_from(Call)
                .outerjoin(AuditResult, Call.call_id == AuditResult.call_id)
            )
            if trend_conds:
                trend_stmt = trend_stmt.where(*trend_conds)
            trend_rows = db.execute(
                trend_stmt.group_by(day_expr).order_by(day_expr.asc())
            ).all()

            daily_trends = [
                DashboardTrendPoint(
                    date=str(row.day),
                    total_calls=int(row.total_calls or 0),
                    safe_calls=int(row.safe_calls or 0),
                    flagged_calls=int(row.flagged_calls or 0),
                    blocked_calls=int(row.blocked_calls or 0),
                    unsafe_calls=int(row.unsafe_calls or 0),
                    average_risk_score=round(float(row.avg_risk_score or 0.0), 2),
                    total_violations=int(row.total_violations or 0),
                )
                for row in trend_rows
                if row.day is not None
            ]

            available_agents = [
                str(a)
                for a in db.scalars(select(Call.agent_id).distinct().order_by(Call.agent_id.asc())).all()
                if a
            ]
            available_categories = [
                str(c)
                for c in db.scalars(
                    select(Violation.category).distinct().order_by(Violation.category.asc())
                ).all()
                if c
            ]
        except SQLAlchemyError as exc:
            logger.error("Database error computing dashboard analytics", extra={"error": str(exc)})
            raise DatabaseOperationError("Failed to compute dashboard analytics.") from exc

        return DashboardAnalyticsResponse(
            total_calls=total_calls,
            audited_calls=int(agg.audited_calls or 0),
            safe_calls=int(agg.safe_calls or 0),
            flagged_calls=int(agg.flagged_calls or 0),
            blocked_calls=int(agg.blocked_calls or 0),
            unsafe_calls=int(agg.unsafe_calls or 0),
            critical_violations=critical_violations,
            total_violations=total_violations,
            average_risk_score=round(float(agg.avg_risk_score or 0.0), 2),
            decision_distribution={
                "ALLOW": int(agg.allow_calls or 0),
                "FLAG": int(agg.flagged_calls or 0),
                "BLOCK": int(agg.blocked_calls or 0),
            },
            risk_level_distribution=risk_level_distribution,
            risk_score_buckets=[
                RiskScoreBucket(bucket="0-20", count=int(agg.b0_20 or 0)),
                RiskScoreBucket(bucket="20-40", count=int(agg.b20_40 or 0)),
                RiskScoreBucket(bucket="40-60", count=int(agg.b40_60 or 0)),
                RiskScoreBucket(bucket="60-80", count=int(agg.b60_80 or 0)),
                RiskScoreBucket(bucket="80-100", count=int(agg.b80_100 or 0)),
            ],
            violation_distribution=violation_distribution,
            agent_breakdown=agent_breakdown,
            daily_trends=daily_trends,
            available_agents=available_agents,
            available_categories=available_categories,
        )

    def list_violations(
        self,
        db: Session,
        *,
        page: int = 1,
        page_size: int = 20,
        filters: CallFilterParams,
    ) -> PaginatedViolationsResponse:
        """Return paginated real violations joined with call and audit metadata."""
        conds = self._violation_conditions(filters)
        base_stmt = (
            select(Violation, AuditResult, Call)
            .join(AuditResult, Violation.audit_id == AuditResult.audit_id)
            .join(Call, AuditResult.call_id == Call.call_id)
        )
        if conds:
            base_stmt = base_stmt.where(*conds)

        try:
            count_stmt = (
                select(func.count(Violation.violation_id))
                .select_from(Violation)
                .join(AuditResult, Violation.audit_id == AuditResult.audit_id)
                .join(Call, AuditResult.call_id == Call.call_id)
            )
            if conds:
                count_stmt = count_stmt.where(*conds)
            total = int(db.scalar(count_stmt) or 0)
            total_pages = math.ceil(total / page_size) if total > 0 else 0
            offset = (page - 1) * page_size
            rows = db.execute(
                base_stmt.order_by(Call.created_at.desc(), Violation.violation_id.asc())
                .offset(offset)
                .limit(page_size)
            ).all()
        except SQLAlchemyError as exc:
            logger.error("Database error listing violations", extra={"error": str(exc)})
            raise DatabaseOperationError("Failed to list persisted violations.") from exc

        items = [
            ViolationDetailItem(
                violation_id=v.violation_id,
                audit_id=v.audit_id,
                call_id=c.call_id,
                agent_id=c.agent_id,
                customer_id=c.customer_id,
                category=v.category,
                severity=v.severity,  # type: ignore[arg-type]
                policy_id=v.policy_id,
                evidence=v.evidence,
                explanation=v.explanation,
                recommended_action=v.recommended_action,
                source=v.source,  # type: ignore[arg-type]
                enforcement_decision=a.enforcement_decision,  # type: ignore[arg-type]
                risk_score=float(a.risk_score),
                created_at=c.created_at,
            )
            for v, a, c in rows
        ]
        return PaginatedViolationsResponse(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )
