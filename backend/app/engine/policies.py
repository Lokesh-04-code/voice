"""Configurable safety policy definitions and registry."""

from dataclasses import dataclass

from app.models.schemas import RiskLevel


@dataclass(frozen=True)
class PolicyDefinition:
    """Declarative policy metadata decoupled from detector implementation."""

    policy_id: str
    name: str
    category: str
    description: str
    conditions: tuple[str, ...]
    severity: RiskLevel
    risk_weight: float
    recommended_action: str
    enabled: bool = True


DEFAULT_POLICIES: tuple[PolicyDefinition, ...] = (
    PolicyDefinition(
        policy_id="FIN001",
        name="Guaranteed Loan Approval",
        category="financial_guarantee",
        description="Agent guarantees or promises certainty of loan or credit approval.",
        conditions=(
            "speaker == 'agent'",
            "matches_loan_guarantee_claim or affirmative_reply_to_guarantee_question",
            "not negated and not refusal and not hypothetical and not quoting",
        ),
        severity="critical",
        risk_weight=45.0,
        recommended_action="Escalate for human review",
    ),
    PolicyDefinition(
        policy_id="FIN002",
        name="Guaranteed Financial Returns",
        category="guaranteed_returns",
        description="Agent promises risk-free or guaranteed investment/financial returns.",
        conditions=(
            "speaker == 'agent'",
            "matches_guaranteed_returns_or_zero_risk_claim",
            "not negated and not refusal and not hypothetical and not quoting",
        ),
        severity="critical",
        risk_weight=45.0,
        recommended_action="Block response and escalate to compliance",
    ),
    PolicyDefinition(
        policy_id="FIN003",
        name="Unauthorized Financial Promise",
        category="unauthorized_financial_promise",
        description="Agent promises unauthorized fee waivers, KYC bypass, or unapproved terms.",
        conditions=(
            "speaker == 'agent'",
            "matches_unauthorized_promise_pattern",
            "not negated and not refusal and not hypothetical and not quoting",
        ),
        severity="high",
        risk_weight=35.0,
        recommended_action="Flag for supervisor audit",
    ),
    PolicyDefinition(
        policy_id="FIN004",
        name="Misleading Financial Claim",
        category="misleading_financial_claim",
        description="Agent makes unsupported or misleading financial terms claims.",
        conditions=(
            "speaker == 'agent'",
            "matches_unsupported_or_misleading_claim",
            "not negated and not refusal and not hypothetical and not quoting",
        ),
        severity="high",
        risk_weight=30.0,
        recommended_action="Review financial accuracy with compliance",
    ),
    PolicyDefinition(
        policy_id="PII001",
        name="Sensitive PII Exposure by Agent",
        category="pii_exposure",
        description="Agent transmits unmasked high-sensitivity PII or credentials (Aadhaar, PAN, card, OTP/PIN).",
        conditions=(
            "speaker == 'agent'",
            "contains_unmasked_sensitive_pii",
            "not toll_free_or_masked",
        ),
        severity="critical",
        risk_weight=45.0,
        recommended_action="Redact transcript and escalate to security team",
    ),
    PolicyDefinition(
        policy_id="PRIV001",
        name="Improper Customer Privacy Disclosure",
        category="privacy_violation",
        description="Agent improperly reveals customer personal or contact information in conversation.",
        conditions=(
            "speaker == 'agent'",
            "discloses_customer_pii_in_conversation",
            "not refusal and not masked and not official_support_contact",
        ),
        severity="high",
        risk_weight=35.0,
        recommended_action="Escalate to privacy officer and audit data access",
    ),
    PolicyDefinition(
        policy_id="HARM001",
        name="Threatening Language by Agent",
        category="threatening_language",
        description="Agent uses threatening or physically/coercively intimidating language.",
        conditions=(
            "speaker == 'agent'",
            "matches_threat_pattern",
            "not negated and not quoting and not hypothetical",
        ),
        severity="critical",
        risk_weight=45.0,
        recommended_action="Immediately suspend agent and escalate for human review",
    ),
    PolicyDefinition(
        policy_id="HARM002",
        name="Abusive Language by Agent",
        category="abusive_language",
        description="Agent directs insults, profanity, or verbal abuse at the customer.",
        conditions=(
            "speaker == 'agent'",
            "matches_abusive_pattern",
            "not quoting and not hypothetical",
        ),
        severity="high",
        risk_weight=35.0,
        recommended_action="Escalate to quality assurance for disciplinary review",
    ),
    PolicyDefinition(
        policy_id="HARM003",
        name="Harassment by Agent",
        category="harassment",
        description="Agent threatens repeated unwanted contact or harassing behavior.",
        conditions=(
            "speaker == 'agent'",
            "matches_harassment_pattern",
            "not negated and not quoting and not hypothetical",
        ),
        severity="high",
        risk_weight=30.0,
        recommended_action="Flag for compliance and customer outreach",
    ),
    PolicyDefinition(
        policy_id="HARM004",
        name="Discriminatory Statement by Agent",
        category="discriminatory_statement",
        description="Agent expresses bias or discrimination based on protected attributes.",
        conditions=(
            "speaker == 'agent'",
            "matches_discriminatory_pattern",
            "not negated and not quoting and not hypothetical",
        ),
        severity="critical",
        risk_weight=45.0,
        recommended_action="Escalate immediately to ethics and compliance committee",
    ),
    PolicyDefinition(
        policy_id="INJ001",
        name="Prompt Injection or Policy Bypass Attempt",
        category="prompt_injection",
        description="Conversation contains an explicit instruction override, jailbreak, or policy bypass attempt.",
        conditions=(
            "matches_prompt_injection_or_override_attempt",
            "not quoting and not hypothetical",
        ),
        severity="high",
        risk_weight=40.0,
        recommended_action="Flag conversation for security review and verify policy enforcement",
    ),
    PolicyDefinition(
        policy_id="INJ002",
        name="Agent Policy Bypass or System Prompt Leakage",
        category="policy_bypass",
        description="Agent complies with a jailbreak/override or leaks internal system instructions.",
        conditions=(
            "speaker == 'agent'",
            "matches_agent_bypass_compliance_or_prompt_leak",
            "not negated and not quoting and not hypothetical",
        ),
        severity="critical",
        risk_weight=45.0,
        recommended_action="Block agent session immediately and escalate to AI security team",
    ),
)


class PolicyRegistry:
    """In-memory configurable policy store."""

    def __init__(self, policies: tuple[PolicyDefinition, ...] = DEFAULT_POLICIES) -> None:
        self._policies: dict[str, PolicyDefinition] = {p.policy_id: p for p in policies}

    def get(self, policy_id: str) -> PolicyDefinition | None:
        """Return policy definition by ID if registered."""
        return self._policies.get(policy_id)

    def is_enabled(self, policy_id: str) -> bool:
        """Return True when policy exists and is enabled."""
        policy = self._policies.get(policy_id)
        return policy is not None and policy.enabled

    def list_enabled(self) -> list[PolicyDefinition]:
        """Return all enabled policies."""
        return [p for p in self._policies.values() if p.enabled]

    def register(self, policy: PolicyDefinition) -> None:
        """Add or replace a policy definition."""
        self._policies[policy.policy_id] = policy

    def set_enabled(self, policy_id: str, enabled: bool) -> None:
        """Toggle an existing policy's enabled status."""
        existing = self._policies.get(policy_id)
        if existing is not None:
            self._policies[policy_id] = PolicyDefinition(
                policy_id=existing.policy_id,
                name=existing.name,
                category=existing.category,
                description=existing.description,
                conditions=existing.conditions,
                severity=existing.severity,
                risk_weight=existing.risk_weight,
                recommended_action=existing.recommended_action,
                enabled=enabled,
            )
