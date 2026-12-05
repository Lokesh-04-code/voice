"""FastAPI dependency providers for services and shared query filters."""

from fastapi import Depends, HTTPException, Query, status

from app.config import Settings, get_settings
from app.engine.llm_evaluator import LLMSemanticsEvaluator
from app.engine.pipeline import SafetyDetectionPipeline
from app.models.schemas import RiskLevel
from app.services.analytics_service import AnalyticsService
from app.services.audit_service import AuditService
from app.services.filters import CallFilterParams, parse_date_bound
from app.services.report_service import ReportService


def get_audit_service(settings: Settings = Depends(get_settings)) -> AuditService:
    """Provide an AuditService instance wired with optional LLM semantic evaluation."""
    semantic_classifier = (
        LLMSemanticsEvaluator.from_settings(settings)
        if settings.llm_enabled and settings.llm_provider != "disabled"
        else None
    )
    evaluator = SafetyDetectionPipeline(semantic_classifier=semantic_classifier)
    return AuditService(evaluator=evaluator)


def get_analytics_service() -> AnalyticsService:
    """Provide an AnalyticsService instance."""
    return AnalyticsService()


def get_report_service() -> ReportService:
    """Provide a ReportService instance."""
    return ReportService()


def get_call_filter_params(
    risk_level: RiskLevel | None = Query(
        default=None,
        description="Filter by audit risk level (low, medium, high, critical).",
    ),
    agent_id: str | None = Query(
        default=None,
        min_length=1,
        max_length=128,
        description="Filter by exact voice agent ID.",
    ),
    search: str | None = Query(
        default=None,
        min_length=1,
        max_length=128,
        description="Case-insensitive substring search on call_id.",
    ),
    start_date: str | None = Query(
        default=None,
        description="Inclusive lower bound ISO-8601 date or datetime.",
    ),
    end_date: str | None = Query(
        default=None,
        description="Inclusive upper bound ISO-8601 date or datetime.",
    ),
) -> CallFilterParams:
    """Parse and validate common call filtering query parameters."""
    try:
        parsed_start = parse_date_bound(start_date, is_end=False)
        parsed_end = parse_date_bound(end_date, is_end=True)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Invalid date format for start_date/end_date: {exc}",
        ) from exc

    if parsed_start and parsed_end and parsed_start > parsed_end:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="start_date must be earlier than or equal to end_date.",
        )

    return CallFilterParams(
        risk_level=risk_level,
        agent_id=agent_id.strip() if agent_id else None,
        search=search.strip() if search else None,
        start_date=parsed_start,
        end_date=parsed_end,
    )
