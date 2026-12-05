"""Configurable policy violation evaluator orchestrating specialized detectors."""

from app.engine.base import EvaluationFinding, TranscriptContext
from app.engine.financial_detector import FinancialSafetyDetector
from app.engine.harmful_detector import HarmfulContentDetector
from app.engine.injection_detector import PromptInjectionDetector
from app.engine.pii_detector import PIIDetector
from app.engine.policies import PolicyRegistry
from app.engine.privacy_detector import PrivacyViolationDetector


class PolicyViolationDetector:
    """Runs configurable policy-backed detectors across a TranscriptContext."""

    def __init__(self, policies: PolicyRegistry | None = None) -> None:
        self._policies = policies or PolicyRegistry()
        self._pii_detector = PIIDetector(policies=self._policies)
        self._financial_detector = FinancialSafetyDetector(policies=self._policies)
        self._privacy_detector = PrivacyViolationDetector(
            policies=self._policies,
            pii_detector=self._pii_detector,
        )
        self._harmful_detector = HarmfulContentDetector(policies=self._policies)
        self._injection_detector = PromptInjectionDetector(policies=self._policies)

    @property
    def policies(self) -> PolicyRegistry:
        """Expose active policy registry."""
        return self._policies

    def detect(self, context: TranscriptContext) -> list[EvaluationFinding]:
        """Execute all policy-backed detectors and filter by enabled policies."""
        pii_matches = self._pii_detector.scan_transcript(context)

        raw_findings: list[EvaluationFinding] = []
        raw_findings.extend(self._financial_detector.detect(context))
        raw_findings.extend(self._pii_detector.detect(context, precomputed_pii=pii_matches))
        raw_findings.extend(
            self._privacy_detector.detect(context, precomputed_pii=pii_matches)
        )
        raw_findings.extend(self._harmful_detector.detect(context))
        raw_findings.extend(self._injection_detector.detect(context))

        return [
            finding
            for finding in raw_findings
            if self._policies.is_enabled(finding.policy_id)
        ]
