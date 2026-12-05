"""Health-check API endpoints."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.config import Settings, get_settings
from app.database import check_database_health, get_database_dialect

router = APIRouter(tags=["Health"])


class HealthResponse(BaseModel):
    """Structured health-check response schema."""

    status: str
    service: str
    version: str
    environment: str
    database: str
    dialect: str
    timestamp: str


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Service health check",
)
def health_check(settings: Settings = Depends(get_settings)) -> JSONResponse:
    """Return service readiness and database connectivity status."""
    db_ok = check_database_health()
    overall_status = "healthy" if db_ok else "degraded"
    http_status = status.HTTP_200_OK if db_ok else status.HTTP_503_SERVICE_UNAVAILABLE

    payload = HealthResponse(
        status=overall_status,
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        database="connected" if db_ok else "disconnected",
        dialect=get_database_dialect(),
        timestamp=datetime.now(timezone.utc).isoformat(),
    )
    return JSONResponse(status_code=http_status, content=payload.model_dump())
