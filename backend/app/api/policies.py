"""Read-only safety policy inspection API endpoints."""

from fastapi import APIRouter

from app.engine.policies import DEFAULT_POLICIES, PolicyRegistry
from app.models.schemas import PoliciesListResponse, PolicyDefinitionResponse

router = APIRouter(prefix="/policies", tags=["Policies"])


@router.get(
    "",
    response_model=PoliciesListResponse,
    summary="List configured safety policies (read-only)",
)
def list_policies() -> PoliciesListResponse:
    """Return all configured safety policies from the policy registry."""
    registry = PolicyRegistry(DEFAULT_POLICIES)
    items = [
        PolicyDefinitionResponse(
            policy_id=policy.policy_id,
            name=policy.name,
            category=policy.category,
            description=policy.description,
            conditions=list(policy.conditions),
            severity=policy.severity,
            risk_weight=policy.risk_weight,
            recommended_action=policy.recommended_action,
            enabled=policy.enabled,
        )
        for policy in DEFAULT_POLICIES
        if registry.get(policy.policy_id) is not None
    ]
    return PoliciesListResponse(total=len(items), policies=items)
