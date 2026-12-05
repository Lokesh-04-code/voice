"""Analytics API endpoints."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_analytics_service, get_call_filter_params
from app.database import get_db
from app.models.schemas import (
    AnalyticsResponse,
    AnalyticsTrendsResponse,
    DashboardAnalyticsResponse,
    PaginatedViolationsResponse,
)
from app.services.analytics_service import AnalyticsService
from app.services.filters import CallFilterParams

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.get(
    "",
    response_model=AnalyticsResponse,
    summary="Get aggregated call safety and audit analytics",
)
def get_analytics(
    db: Session = Depends(get_db),
    analytics_service: AnalyticsService = Depends(get_analytics_service),
) -> AnalyticsResponse:
    """Return real-time aggregated metrics from persisted call audits."""
    return analytics_service.get_analytics(db)


@router.get(
    "/trends",
    response_model=AnalyticsTrendsResponse,
    summary="Get daily call volume and safety trend time series",
)
def get_analytics_trends(
    days: int = Query(default=30, ge=1, le=365, description="Lookback window in days."),
    db: Session = Depends(get_db),
    analytics_service: AnalyticsService = Depends(get_analytics_service),
) -> AnalyticsTrendsResponse:
    """Return daily aggregated call counts, risk averages, and violation totals."""
    return analytics_service.get_trends(db, days=days)


@router.get(
    "/dashboard",
    response_model=DashboardAnalyticsResponse,
    summary="Get filtered Phase 5 dashboard analytics, agent comparison, and risk histogram",
)
def get_dashboard_analytics(
    days: int = Query(default=30, ge=1, le=365, description="Trend lookback window in days."),
    filters: CallFilterParams = Depends(get_call_filter_params),
    db: Session = Depends(get_db),
    analytics_service: AnalyticsService = Depends(get_analytics_service),
) -> DashboardAnalyticsResponse:
    """Return real filtered Supabase aggregations for the SaaS overview and analytics views."""
    return analytics_service.get_dashboard_analytics(db, filters=filters, days=days)


@router.get(
    "/violations",
    response_model=PaginatedViolationsResponse,
    summary="List paginated policy violations with call and severity filters",
)
def list_violations(
    page: int = Query(default=1, ge=1, description="1-based page number."),
    page_size: int = Query(default=20, ge=1, le=100, description="Items per page (max 100)."),
    filters: CallFilterParams = Depends(get_call_filter_params),
    db: Session = Depends(get_db),
    analytics_service: AnalyticsService = Depends(get_analytics_service),
) -> PaginatedViolationsResponse:
    """Return paginated persisted policy violations joined with parent call metadata."""
    return analytics_service.list_violations(
        db,
        page=page,
        page_size=page_size,
        filters=filters,
    )
