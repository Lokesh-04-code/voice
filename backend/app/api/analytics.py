"""Analytics API endpoints."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_analytics_service
from app.database import get_db
from app.models.schemas import AnalyticsResponse, AnalyticsTrendsResponse
from app.services.analytics_service import AnalyticsService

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
