"""External AI agent pre-delivery check and invariant verification endpoints."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_audit_service, verify_monitoring_api_key
from app.database import get_db
from app.engine.invariant_checker import DEFAULT_INVARIANTS, EnforcementDecision, InvariantRegistry
from app.models.schemas import (
    AgentResponseCheckRequest,
    AgentResponseCheckResponse,
    InvariantAuditLogsListResponse,
    InvariantDefinitionResponse,
    InvariantsListResponse,
)
from app.services.audit_service import AuditService

router = APIRouter(
    prefix="/agent",
    tags=["Agent Guard & Invariants"],
    dependencies=[Depends(verify_monitoring_api_key)],
)


@router.post(
    "/check",
    response_model=AgentResponseCheckResponse,
    summary="Pre-delivery safety & invariant check for external AI agent responses",
)
def check_agent_response(
    payload: AgentResponseCheckRequest,
    db: Session = Depends(get_db),
    audit_service: AuditService = Depends(get_audit_service),
) -> AgentResponseCheckResponse:
    """Evaluate a proposed agent response before user delivery and return ALLOW, FLAG, or BLOCK."""
    return audit_service.check_agent_response(db, payload)


@router.get(
    "/invariants",
    response_model=InvariantsListResponse,
    summary="List registered safety, risk, and fail-safe invariants",
)
def list_invariants() -> InvariantsListResponse:
    """Return all invariant definitions from the active InvariantRegistry."""
    registry = InvariantRegistry(DEFAULT_INVARIANTS)
    items = [
        InvariantDefinitionResponse(
            invariant_id=inv.invariant_id,
            name=inv.name,
            description=inv.description,
            severity=inv.severity,
            category=inv.category,
            enabled=inv.enabled,
        )
        for inv in registry.list_all()
    ]
    return InvariantsListResponse(total=len(items), invariants=items)


@router.get(
    "/audit-logs",
    response_model=InvariantAuditLogsListResponse,
    summary="List persisted non-PII invariant verification audit logs",
)
def list_invariant_audit_logs(
    decision: EnforcementDecision | None = Query(
        default=None,
        description="Filter by enforcement decision (ALLOW, FLAG, BLOCK).",
    ),
    agent_id: str | None = Query(
        default=None,
        min_length=1,
        max_length=128,
        description="Filter by agent ID.",
    ),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    audit_service: AuditService = Depends(get_audit_service),
) -> InvariantAuditLogsListResponse:
    """Return persisted invariant check audit trail records (without raw PII)."""
    return audit_service.list_invariant_audit_logs(
        db,
        decision=decision,
        agent_id=agent_id.strip() if agent_id else None,
        limit=limit,
    )
