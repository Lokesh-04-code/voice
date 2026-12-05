"""End-to-end safety detection pipeline implementing AuditEvaluator."""

from app.engine.base import EvaluationOutcome, SemanticClassifier
from app.engine.context import ContextAnalyzer
from app.engine.policies import PolicyRegistry
from app.engine.policy_detector import PolicyViolationDetector
from app.engine.risk_scorer import RiskScorer, RiskScoringConfig
from app.models.schemas import CallAuditRequest
from app.utils.logger import get_logger

logger = get_logger(__name__)


class SafetyDetectionPipeline:
    """Orchestrates context analysis, policy detectors, and risk scoring."""

    def __init__(
        self,
        *,
        policies: PolicyRegistry | None = None,
        scoring_config: RiskScoringConfig | None = None,
        semantic_classifier: SemanticClassifier | None = None,
    ) -> None:
        self._policies = policies or PolicyRegistry()
        self._context_analyzer = ContextAnalyzer()
        self._policy_detector = PolicyViolationDetector(policies=self._policies)
        self._risk_scorer = RiskScorer(policies=self._policies, config=scoring_config)
        self._semantic_classifier = semantic_classifier

    def evaluate(self, payload: CallAuditRequest) -> EvaluationOutcome:
        """Analyze a call transcript and produce a risk-scored EvaluationOutcome."""
        transcript_ctx = self._context_analyzer.build_transcript_context(payload)
        findings = self._policy_detector.detect(transcript_ctx)

        if self._semantic_classifier is not None:
            findings.extend(self._semantic_classifier.classify(transcript_ctx))

        outcome = self._risk_scorer.score(findings)

        logger.info(
            "Safety detection evaluation completed",
            extra={
                "call_id": payload.call_id,
                "risk_score": outcome.risk_score,
                "risk_level": outcome.risk_level,
                "audit_status": outcome.audit_status,
                "violation_count": len(outcome.findings),
                "policy_ids": [item.policy_id for item in outcome.findings],
            },
        )
        return outcome
