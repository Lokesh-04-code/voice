"""End-to-end safety detection pipeline implementing AuditEvaluator."""

from app.engine.base import EvaluationFinding, EvaluationOutcome, SemanticClassifier
from app.engine.context import ContextAnalyzer
from app.engine.llm_evaluator import LLMEvaluationTelemetry, LLMSemanticsEvaluator
from app.engine.policies import PolicyRegistry
from app.engine.policy_detector import PolicyViolationDetector
from app.engine.risk_scorer import RiskScorer, RiskScoringConfig
from app.models.schemas import CallAuditRequest
from app.utils.logger import get_logger

logger = get_logger(__name__)


class SafetyDetectionPipeline:
    """Orchestrates deterministic context/policy detectors, optional LLM layer, and risk scoring."""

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

    def evaluate_with_baseline(
        self,
        payload: CallAuditRequest,
    ) -> tuple[EvaluationOutcome, EvaluationOutcome, LLMEvaluationTelemetry | None]:
        """Evaluate transcript returning (deterministic_outcome, final_outcome, telemetry)."""
        transcript_ctx = self._context_analyzer.build_transcript_context(payload)
        deterministic_findings = self._policy_detector.detect(transcript_ctx)
        deterministic_outcome = self._risk_scorer.score(deterministic_findings)
        all_findings: list[EvaluationFinding] = list(deterministic_findings)
        telemetry: LLMEvaluationTelemetry | None = None

        if self._semantic_classifier is not None:
            try:
                if isinstance(self._semantic_classifier, LLMSemanticsEvaluator):
                    sem_result = self._semantic_classifier.evaluate_with_telemetry(
                        transcript_ctx,
                        deterministic_findings=deterministic_findings,
                        applicable_policies=self._policies.list_enabled(),
                    )
                    semantic_findings = sem_result.findings
                    telemetry = sem_result.telemetry
                else:
                    semantic_findings = self._semantic_classifier.classify(transcript_ctx)

                for item in semantic_findings:
                    registered = self._policies.get(item.policy_id)
                    if registered is not None and not registered.enabled:
                        continue
                    all_findings.append(item)
            except Exception as exc:
                logger.warning(
                    "Semantic classifier raised unexpectedly; retaining deterministic findings",
                    extra={"call_id": payload.call_id, "error": str(exc)},
                )

        final_outcome = self._risk_scorer.score(all_findings)

        logger.info(
            "Safety detection evaluation completed",
            extra={
                "call_id": payload.call_id,
                "risk_score": final_outcome.risk_score,
                "risk_level": final_outcome.risk_level,
                "audit_status": final_outcome.audit_status,
                "violation_count": len(final_outcome.findings),
                "policy_ids": [item.policy_id for item in final_outcome.findings],
                "llm_status": telemetry.status if telemetry else "not_configured",
            },
        )
        return deterministic_outcome, final_outcome, telemetry

    def evaluate_detailed(
        self,
        payload: CallAuditRequest,
    ) -> tuple[EvaluationOutcome, LLMEvaluationTelemetry | None]:
        """Analyze a transcript and return (EvaluationOutcome, optional LLMEvaluationTelemetry)."""
        _det, final_outcome, telemetry = self.evaluate_with_baseline(payload)
        return final_outcome, telemetry

    def evaluate(self, payload: CallAuditRequest) -> EvaluationOutcome:
        """Analyze a call transcript and produce a risk-scored EvaluationOutcome."""
        outcome, _telemetry = self.evaluate_detailed(payload)
        return outcome
