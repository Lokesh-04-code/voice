"""FastAPI dependency providers for services, authentication, and shared query filters."""

import secrets

from fastapi import Depends, HTTPException, Query, Request, WebSocket, status

from app.config import Settings, get_settings
from app.engine.llm_evaluator import LLMSemanticsEvaluator
from app.engine.pipeline import SafetyDetectionPipeline
from app.models.schemas import EnforcementDecision, RiskLevel
from app.services.analytics_service import AnalyticsService
from app.services.audit_service import AuditService
from app.services.filters import CallFilterParams, parse_date_bound
from app.services.realtime_service import RealtimeMonitoringService
from app.services.report_service import ReportService


def _extract_bearer_or_api_key(
    api_key_header: str | None,
    auth_header: str | None,
    query_token: str | None = None,
) -> str:
    if api_key_header:
        return api_key_header.strip()
    if auth_header and auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    if query_token:
        return query_token.strip()
    return ""


def verify_monitoring_api_key(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> None:
    """Enforce API-key auth on monitoring/enforcement HTTP endpoints when configured."""
    expected = settings.monitoring_api_key.strip()
    if not settings.monitoring_auth_required and not expected:
        return
    provided = _extract_bearer_or_api_key(
        request.headers.get("x-api-key"),
        request.headers.get("authorization"),
    )
    if not expected or not provided or not secrets.compare_digest(provided, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing monitoring API key.",
        )


def verify_websocket_auth(websocket: WebSocket, settings: Settings) -> bool:
    """Verify WebSocket monitoring connection credentials using timing-safe comparison."""
    expected = settings.monitoring_api_key.strip()
    if not settings.monitoring_auth_required and not expected:
        return True
    provided = _extract_bearer_or_api_key(
        websocket.headers.get("x-api-key"),
        websocket.headers.get("authorization"),
        websocket.query_params.get("api_key"),
    )
    return bool(expected and provided and secrets.compare_digest(provided, expected))


def get_safety_pipeline(settings: Settings = Depends(get_settings)) -> SafetyDetectionPipeline:
    """Provide a SafetyDetectionPipeline wired with optional LLM semantic evaluation."""
    semantic_classifier = (
        LLMSemanticsEvaluator.from_settings(settings)
        if settings.llm_enabled and settings.llm_provider != "disabled"
        else None
    )
    return SafetyDetectionPipeline(semantic_classifier=semantic_classifier)


def get_audit_service(settings: Settings = Depends(get_settings)) -> AuditService:
    """Provide an AuditService instance wired with optional LLM semantic evaluation."""
    return AuditService(evaluator=get_safety_pipeline(settings))


def get_realtime_service(
    settings: Settings = Depends(get_settings),
) -> RealtimeMonitoringService:
    """Provide a RealtimeMonitoringService wired with safety pipeline and timeout."""
    return RealtimeMonitoringService(
        evaluator=get_safety_pipeline(settings),
        eval_timeout_sec=settings.realtime_eval_timeout_sec,
    )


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
    category: str | None = Query(
        default=None,
        min_length=1,
        max_length=128,
        description="Filter calls containing at least one violation in this category.",
    ),
    decision: EnforcementDecision | None = Query(
        default=None,
        description="Filter by enforcement decision (ALLOW, FLAG, BLOCK).",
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
        category=category.strip() if category else None,
        decision=decision,
    )
