"""Context-aware privacy violation detector for agent PII disclosures."""

import re

from app.engine.base import ClauseContext, EvaluationFinding, TranscriptContext
from app.engine.pii_detector import PIIDetector, PIIMatch
from app.engine.policies import PolicyRegistry

_OFFICIAL_SUPPORT_EMAIL_RE = re.compile(
    r"\b(?:support|help|care|contact|info|noreply)@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b",
    re.IGNORECASE,
)

_AGENT_REQUESTING_INFO_RE = re.compile(
    r"\b(please\s+(?:share|provide|confirm|enter|verify)|can\s+you\s+(?:share|provide|confirm)|do\s+not\s+share)\b",
    re.IGNORECASE,
)

_DISCLOSURE_CUE_RE = re.compile(
    r"\b("
    r"your\s+(?:phone|mobile|number|email|aadhaar|aadhar|pan|card|account|otp|pin|ssn)|"
    r"customer(?:'s)?\s+(?:phone|mobile|number|email|aadhaar|aadhar|pan|card|account|otp|pin)|"
    r"registered\s+(?:phone|mobile|number|email)|"
    r"belongs\s+to|on\s+file\s+is|number\s+is|email\s+is|id\s+is"
    r")\b",
    re.IGNORECASE,
)


def _is_official_support_email(clause_text: str) -> bool:
    return bool(_OFFICIAL_SUPPORT_EMAIL_RE.search(clause_text))


class PrivacyViolationDetector:
    """Detects improper disclosure of sensitive customer information by the agent."""

    def __init__(
        self,
        policies: PolicyRegistry | None = None,
        pii_detector: PIIDetector | None = None,
    ) -> None:
        self._policies = policies or PolicyRegistry()
        self._pii_detector = pii_detector or PIIDetector(policies=self._policies)

    @staticmethod
    def _matching_clause(clauses: tuple[ClauseContext, ...], clause_text: str) -> ClauseContext | None:
        for clause in clauses:
            if clause.text == clause_text:
                return clause
        return None

    @staticmethod
    def _is_improper_disclosure(match: PIIMatch, clause: ClauseContext | None) -> bool:
        if match.speaker != "agent":
            return False
        if match.is_official_helpline:
            return False
        if match.pii_type == "email" and _is_official_support_email(match.clause_text):
            return False
        if clause is not None and (clause.is_negated or clause.is_refusal or clause.is_hypothetical):
            return False
        if _AGENT_REQUESTING_INFO_RE.search(match.clause_text) and not _DISCLOSURE_CUE_RE.search(
            match.clause_text
        ):
            return False
        return True

    def detect(
        self,
        context: TranscriptContext,
        *,
        precomputed_pii: list[PIIMatch] | None = None,
    ) -> list[EvaluationFinding]:
        """Identify agent turns that improperly expose customer PII."""
        policy = self._policies.get("PRIV001")
        if policy is None or not policy.enabled:
            return []

        pii_matches = (
            precomputed_pii
            if precomputed_pii is not None
            else self._pii_detector.scan_transcript(context)
        )
        turn_map = {turn.turn_index: turn for turn in context.turns}
        findings: list[EvaluationFinding] = []

        for match in pii_matches:
            turn = turn_map.get(match.turn_index)
            clause = self._matching_clause(turn.clauses, match.clause_text) if turn else None
            if not self._is_improper_disclosure(match, clause):
                continue

            findings.append(
                EvaluationFinding(
                    category=policy.category,
                    severity=policy.severity,
                    policy_id=policy.policy_id,
                    evidence=(
                        f"Agent disclosed customer {match.pii_type} "
                        f"({match.masked_value})"
                    ),
                    recommended_action=policy.recommended_action,
                    turn_index=match.turn_index,
                    dedup_key=f"pii:{match.turn_index}:{match.pii_type}:{match.masked_value}",
                    explanation=(
                        f"Agent turn {match.turn_index} improperly disclosed customer {match.pii_type} "
                        f"({match.masked_value}) without refusal/hypothetical framing."
                    ),
                    source="deterministic",
                )
            )

        return findings
