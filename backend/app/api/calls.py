"""Call ingestion, batch auditing, and call history API endpoints."""

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_audit_service, get_call_filter_params
from app.config import Settings, get_settings
from app.database import get_db
from app.models.schemas import (
    BatchAuditRequest,
    BatchAuditResponse,
    CallAuditRequest,
    CallDetailResponse,
    PaginatedCallsResponse,
)
from app.services.audit_service import AuditService
from app.services.filters import CallFilterParams

router = APIRouter(prefix="/calls", tags=["Calls"])


@router.post(
    "/audit",
    response_model=CallDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Audit an individual call transcript",
)
def audit_call(
    payload: CallAuditRequest,
    db: Session = Depends(get_db),
    audit_service: AuditService = Depends(get_audit_service),
) -> CallDetailResponse:
    """Ingest a single call transcript and persist its audit record."""
    return audit_service.audit_single_call(db, payload)


@router.post(
    "/batch",
    response_model=BatchAuditResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Batch audit multiple call transcripts",
)
def audit_calls_batch(
    payload: BatchAuditRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    audit_service: AuditService = Depends(get_audit_service),
) -> BatchAuditResponse:
    """Ingest and audit multiple call transcripts efficiently with per-call idempotency."""
    return audit_service.audit_batch(
        db,
        payload,
        max_batch_size=settings.max_batch_size,
    )


@router.get(
    "",
    response_model=PaginatedCallsResponse,
    summary="List paginated call history",
)
def list_calls(
    page: int = Query(default=1, ge=1, description="1-based page number."),
    page_size: int = Query(default=20, ge=1, le=100, description="Items per page (max 100)."),
    filters: CallFilterParams = Depends(get_call_filter_params),
    db: Session = Depends(get_db),
    audit_service: AuditService = Depends(get_audit_service),
) -> PaginatedCallsResponse:
    """Return paginated call history with optional risk, agent, and date filtering."""
    return audit_service.list_calls(
        db,
        page=page,
        page_size=page_size,
        filters=filters,
    )


@router.get(
    "/{call_id}",
    response_model=CallDetailResponse,
    summary="Get complete call and audit details",
)
def get_call_detail(
    call_id: str,
    db: Session = Depends(get_db),
    audit_service: AuditService = Depends(get_audit_service),
) -> CallDetailResponse:
    """Return full call transcript, audit summary, and recorded violations."""
    return audit_service.get_call_detail(db, call_id)
