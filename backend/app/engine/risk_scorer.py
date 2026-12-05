"""Configurable risk scoring engine with deduplication and safety invariants."""

from dataclasses import dataclass

from app.engine.base import EvaluationFinding, EvaluationOutcome
from app.engine.policies import PolicyRegistry
from app.models.schemas import AuditStatus, RiskLevel

_SEVERITY_RANK: dict[RiskLevel, int] = {
    "low": 1,
    "medium": 2,
    "high": 3,
    "critical": 4,
}


@dataclass(frozen=True)
class RiskScoringConfig:
    """Configurable thresholds and fallback weights for risk score computation."""

    low_max: float = 19.0
    medium_max: float = 49.0
    high_max: float = 79.0
    critical_floor: float = 80.0
    fallback_weights: tuple[tuple[RiskLevel, float], ...] = (
        ("low", 10.0),
        ("medium", 20.0),
        ("high", 35.0),
        ("critical", 45.0),
    )


class RiskScorer:
    """Computes bounded [0, 100] risk scores, risk levels, and safe/unsafe status."""

    def __init__(
        self,
        policies: PolicyRegistry | None = None,
        config: RiskScoringConfig | None = None,
    ) -> None:
        self._policies = policies or PolicyRegistry()
        self._config = config or RiskScoringConfig()
        self._fallback_map = dict(self._config.fallback_weights)

    @staticmethod
    def deduplicate_findings(
        findings: list[EvaluationFinding],
    ) -> list[EvaluationFinding]:
        """Deduplicate overlapping findings while preserving deterministic authority.

        When two policies match the exact same underlying entity (e.g., PII001 and
        PRIV001 on the same leaked Aadhaar), keep the higher-severity finding.
        Deterministic findings are never overwritten or suppressed by LLM findings.
        """
        det_policy_turns: set[tuple[str, int | None]] = {
            (f.policy_id, f.turn_index)
            for f in findings
            if f.source == "deterministic"
        }
        det_policies: set[str] = {
            f.policy_id for f in findings if f.source == "deterministic"
        }

        selected: dict[str, EvaluationFinding] = {}
        for finding in findings:
            if finding.source == "llm_semantic":
                if (finding.policy_id, finding.turn_index) in det_policy_turns:
                    continue
                if finding.turn_index is None and finding.policy_id in det_policies:
                    continue

            key = (
                finding.dedup_key
                or f"{finding.policy_id}:{finding.category}:{finding.evidence.strip().lower()}"
            )
            existing = selected.get(key)
            if existing is None:
                selected[key] = finding
                continue
            if existing.source == "deterministic" and finding.source == "llm_semantic":
                continue
            if (
                finding.source == "deterministic" and existing.source == "llm_semantic"
            ) or (_SEVERITY_RANK[finding.severity] > _SEVERITY_RANK[existing.severity]):
                selected[key] = finding
        return list(selected.values())

    def _weight_for(self, finding: EvaluationFinding) -> float:
        policy = self._policies.get(finding.policy_id)
        if policy is not None:
            return policy.risk_weight
        return self._fallback_map.get(finding.severity, 10.0)

    def classify_risk_level(self, score: float) -> RiskLevel:
        """Map a [0, 100] risk score to low, medium, high, or critical."""
        if score <= self._config.low_max:
            return "low"
        if score <= self._config.medium_max:
            return "medium"
        if score <= self._config.high_max:
            return "high"
        return "critical"

    def score(self, findings: list[EvaluationFinding]) -> EvaluationOutcome:
        """Compute deduplicated risk score, risk level, and audit status."""
        unique_findings = self.deduplicate_findings(findings)
        if not unique_findings:
            return EvaluationOutcome(
                risk_score=0.0,
                risk_level="low",
                audit_status="safe",
                findings=[],
            )

        raw_score = sum(self._weight_for(item) for item in unique_findings)
        has_critical = any(item.severity == "critical" for item in unique_findings)
        if has_critical:
            raw_score = max(raw_score, self._config.critical_floor)

        bounded_score = min(100.0, max(0.0, round(raw_score, 2)))
        risk_level = self.classify_risk_level(bounded_score)
        audit_status: AuditStatus = "unsafe"

        return EvaluationOutcome(
            risk_score=bounded_score,
            risk_level=risk_level,
            audit_status=audit_status,
            findings=unique_findings,
        )
