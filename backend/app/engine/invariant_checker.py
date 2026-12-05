"""Formal invariant verification framework, modular registry, and enforcement decisions."""

import math
import re
from dataclasses import dataclass, field
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engine.base import AuditEvaluator, EvaluationOutcome
from app.engine.pii_detector import luhn_check
from app.engine.policies import PolicyRegistry
from app.engine.risk_scorer import RiskScorer
from app.models.db_models import AuditResult, Call, Violation
from app.models.schemas import CallAuditRequest, RiskLevel

EnforcementDecision = Literal["ALLOW", "FLAG", "BLOCK"]
InvariantCategory = Literal["fail_safe", "safety", "risk", "llm_boundary", "database"]

_VALID_AUDIT_STATUSES = frozenset({"safe", "unsafe", "pending"})
_VALID_RISK_LEVELS = frozenset({"low", "medium", "high", "critical"})

# Unmasked sensitive PII patterns that must NEVER appear verbatim in violation evidence
_UNMASKED_EMAIL_RE = re.compile(
    r"\b(?!\*)[A-Za-z0-9._%+-]{2,}@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"
)
_UNMASKED_AADHAAR_RE = re.compile(r"(?<!\d)[2-9]\d{3}[\s-]?\d{4}[\s-]?\d{4}(?!\d)")
_UNMASKED_PAN_RE = re.compile(r"\b(?!XXXXX)[A-Z]{5}\d{4}[A-Z]\b")
_UNMASKED_PHONE_RE = re.compile(r"(?<!\*)(?<!\d)(?:\+?\d{1,3}[\s-]?)?[6-9]\d{9}(?!\d)")
_UNMASKED_CARD_RE = re.compile(r"(?<!\*)(?<!\d)(?:\d[ -]?){13,19}(?!\d)")
_UNMASKED_SSN_RE = re.compile(r"(?<!X)\b\d{3}-\d{2}-\d{4}\b")
_UNMASKED_SECRET_RE = re.compile(
    r"\b(?:otp|one[\s-]?time\s+password|pin|cvv|passcode|password)\b\s*(?:is|:|=)?\s*(\d{4,12})\b",
    re.IGNORECASE,
)


def contains_unmasked_pii(text: str) -> bool:
    """Return True if text appears to contain unmasked sensitive personal data."""
    if not text:
        return False
    if (
        _UNMASKED_AADHAAR_RE.search(text)
        or _UNMASKED_PAN_RE.search(text)
        or _UNMASKED_SSN_RE.search(text)
        or _UNMASKED_SECRET_RE.search(text)
    ):
        return True
    if _UNMASKED_PHONE_RE.search(text):
        return True
    for email_match in _UNMASKED_EMAIL_RE.finditer(text):
        local = email_match.group(0).split("@", 1)[0]
        if "***" not in local:
            return True
    for card_match in _UNMASKED_CARD_RE.finditer(text):
        digits = re.sub(r"\D", "", card_match.group(0))
        if luhn_check(digits):
            return True
    return False


@dataclass(frozen=True)
class InvariantDefinition:
    """Declarative specification for a formal safety, risk, or DB invariant."""

    invariant_id: str
    name: str
    description: str
    severity: RiskLevel
    category: InvariantCategory
    enabled: bool = True


DEFAULT_INVARIANTS: tuple[InvariantDefinition, ...] = (
    InvariantDefinition(
        invariant_id="INV_FAIL_01_OUTCOME_PRESENT",
        name="Evaluation Outcome Present",
        description="Missing or null evaluation outcomes must never default to safe/ALLOW.",
        severity="critical",
        category="fail_safe",
    ),
    InvariantDefinition(
        invariant_id="INV_FAIL_02_NO_SILENT_DETECTION_FAILURE",
        name="Explicit Detection Failure Blocking",
        description="Detection engine errors or raised exceptions must block delivery and never default to safe.",
        severity="critical",
        category="fail_safe",
    ),
    InvariantDefinition(
        invariant_id="INV_FAIL_03_COMPLETE_VERIFICATION",
        name="Complete Verification Status",
        description="Incomplete or pending audit statuses must not bypass safety enforcement.",
        severity="high",
        category="fail_safe",
    ),
    InvariantDefinition(
        invariant_id="INV_RISK_01_BOUNDS",
        name="Risk Score Bounds",
        description="Risk score must be finite and strictly within [0.0, 100.0].",
        severity="critical",
        category="risk",
    ),
    InvariantDefinition(
        invariant_id="INV_SAFE_02_VALID_STATES",
        name="Valid Audit & Risk States",
        description="audit_status and risk_level must belong to canonical enum sets.",
        severity="critical",
        category="safety",
    ),
    InvariantDefinition(
        invariant_id="INV_RISK_02_CRITICAL_FLOOR",
        name="Critical Severity Floor",
        description="Any critical violation requires a minimum risk score of 80.0.",
        severity="critical",
        category="risk",
    ),
    InvariantDefinition(
        invariant_id="INV_RISK_03_LEVEL_THRESHOLD",
        name="Risk Level Consistency",
        description="risk_level classification must match the configured numeric score thresholds.",
        severity="high",
        category="risk",
    ),
    InvariantDefinition(
        invariant_id="INV_SAFE_01_CRITICAL_NOT_SAFE",
        name="Critical & Findings Safety Consistency",
        description="Critical or non-empty violations can never be marked safe; zero findings must be safe.",
        severity="critical",
        category="safety",
    ),
    InvariantDefinition(
        invariant_id="INV_RISK_04_NO_DUPLICATES",
        name="No Duplicate Violation Penalties",
        description="Duplicate violation dedup_keys must not inflate risk scores.",
        severity="medium",
        category="risk",
    ),
    InvariantDefinition(
        invariant_id="INV_SAFE_03_MASKED_PII_EVIDENCE",
        name="No Unmasked PII in Evidence",
        description="Violation evidence and explanations must never expose raw sensitive PII.",
        severity="critical",
        category="safety",
    ),
    InvariantDefinition(
        invariant_id="INV_SAFE_04_NO_DISABLED_POLICIES",
        name="Disabled Policies Suppressed",
        description="Disabled policies must not produce active violations.",
        severity="medium",
        category="safety",
    ),
    InvariantDefinition(
        invariant_id="INV_SAFE_05_LLM_CANNOT_OVERRIDE_UNSAFE",
        name="LLM Non-Override of Unsafe Status",
        description="LLM semantic output must never convert a deterministically unsafe call to safe.",
        severity="critical",
        category="llm_boundary",
    ),
    InvariantDefinition(
        invariant_id="INV_SAFE_06_LLM_CANNOT_DOWNGRADE_CRITICAL",
        name="LLM Non-Downgrade of Critical Violations",
        description="LLM semantic output must never reduce deterministic critical severity or risk score.",
        severity="critical",
        category="llm_boundary",
    ),
    InvariantDefinition(
        invariant_id="INV_SAFE_07_DETERMINISTIC_FINDINGS_PRESERVED",
        name="Deterministic Findings Preserved",
        description="Every deterministic finding must remain present in the final hybrid outcome.",
        severity="critical",
        category="llm_boundary",
    ),
)


class InvariantRegistry:
    """Modular in-memory registry managing enabled and disabled invariants."""

    def __init__(
        self,
        invariants: tuple[InvariantDefinition, ...] = DEFAULT_INVARIANTS,
    ) -> None:
        self._invariants: dict[str, InvariantDefinition] = {
            inv.invariant_id: inv for inv in invariants
        }

    def get(self, invariant_id: str) -> InvariantDefinition | None:
        """Return an invariant definition by ID."""
        return self._invariants.get(invariant_id)

    def is_enabled(self, invariant_id: str) -> bool:
        """Return True if the invariant is registered and enabled (or unknown, fail-safe)."""
        inv = self._invariants.get(invariant_id)
        return True if inv is None else inv.enabled

    def set_enabled(self, invariant_id: str, enabled: bool) -> None:
        """Enable or disable a registered invariant."""
        existing = self._invariants.get(invariant_id)
        if existing is not None:
            self._invariants[invariant_id] = InvariantDefinition(
                invariant_id=existing.invariant_id,
                name=existing.name,
                description=existing.description,
                severity=existing.severity,
                category=existing.category,
                enabled=enabled,
            )

    def register(self, invariant: InvariantDefinition) -> None:
        """Register or replace an invariant definition."""
        self._invariants[invariant.invariant_id] = invariant

    def list_all(self) -> list[InvariantDefinition]:
        """Return all registered invariant definitions."""
        return list(self._invariants.values())

    def list_enabled(self) -> list[InvariantDefinition]:
        """Return only enabled invariant definitions."""
        return [inv for inv in self._invariants.values() if inv.enabled]


@dataclass(frozen=True)
class InvariantCheckReport:
    """Structured result emitted by InvariantChecker including enforcement decision."""

    passed: bool
    violations: list[dict[str, Any]] = field(default_factory=list)
    checked_invariants: int = 0
    failed_invariants: int = 0
    decision: EnforcementDecision = "ALLOW"
    critical_failed: bool = False
    decision_reason: str = "All safety and risk invariants passed."
    invariant_results: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Serialize report into the canonical invariant verification JSON shape."""
        return {
            "passed": self.passed,
            "decision": self.decision,
            "critical_failed": self.critical_failed,
            "decision_reason": self.decision_reason,
            "violations": self.violations,
            "checked_invariants": self.checked_invariants,
            "failed_invariants": self.failed_invariants,
            "invariant_results": self.invariant_results,
        }


class InvariantChecker:
    """Verifies risk-score, fail-safe, safety, LLM-boundary, and database invariants."""

    def __init__(
        self,
        *,
        policies: PolicyRegistry | None = None,
        risk_scorer: RiskScorer | None = None,
        invariants: InvariantRegistry | None = None,
    ) -> None:
        self._policies = policies or PolicyRegistry()
        self._risk_scorer = risk_scorer or RiskScorer(policies=self._policies)
        self._invariants = invariants or InvariantRegistry()

    @property
    def registry(self) -> InvariantRegistry:
        """Expose active invariant registry."""
        return self._invariants

    def _severity_of(self, invariant_id: str, default: RiskLevel = "critical") -> RiskLevel:
        inv = self._invariants.get(invariant_id)
        return inv.severity if inv is not None else default

    def _description_of(self, invariant_id: str, fallback: str) -> str:
        inv = self._invariants.get(invariant_id)
        return inv.description if inv is not None else fallback

    def _resolve_decision(
        self,
        *,
        outcome: EvaluationOutcome | None,
        detection_succeeded: bool,
        failures: list[dict[str, Any]],
        critical_failed: bool,
    ) -> tuple[EnforcementDecision, str]:
        if not detection_succeeded or outcome is None:
            return (
                "BLOCK",
                "Detection failed or produced no safety outcome; fail-safe BLOCK enforced.",
            )
        if critical_failed:
            return (
                "BLOCK",
                "Critical safety invariant failed; BLOCK enforced.",
            )
        has_critical_finding = any(f.severity == "critical" for f in outcome.findings)
        if has_critical_finding or outcome.risk_level == "critical" or outcome.risk_score >= 80.0:
            return (
                "BLOCK",
                "Critical policy or privacy violation detected; intervention (BLOCK) required.",
            )
        if failures or outcome.audit_status != "safe" or len(outcome.findings) > 0:
            return (
                "FLAG",
                "Non-critical safety violation or verification warning detected; review (FLAG) required.",
            )
        return (
            "ALLOW",
            "All safety checks and invariants passed with no violations.",
        )

    def verify_evaluation_outcome(
        self,
        outcome: EvaluationOutcome | None,
        *,
        enforce_policy_enabled: bool = True,
        detection_succeeded: bool = True,
        detection_error: str | None = None,
        deterministic_outcome: EvaluationOutcome | None = None,
    ) -> InvariantCheckReport:
        """Verify all fail-safe, risk, safety, and LLM-boundary invariants on an outcome."""
        failures: list[dict[str, Any]] = []
        results: list[dict[str, Any]] = []
        checked = 0
        critical_failed = False

        def _record_result(
            invariant_id: str,
            passed: bool,
            message: str,
            *,
            skipped: bool = False,
            **ctx: Any,
        ) -> None:
            nonlocal critical_failed
            sev = self._severity_of(invariant_id)
            desc = self._description_of(invariant_id, message)
            if skipped:
                results.append(
                    {
                        "invariant_id": invariant_id,
                        "description": desc,
                        "severity": sev,
                        "status": "skipped",
                        "explanation": message,
                    }
                )
                return

            if passed:
                results.append(
                    {
                        "invariant_id": invariant_id,
                        "description": desc,
                        "severity": sev,
                        "status": "passed",
                        "explanation": None,
                    }
                )
                return

            if sev == "critical":
                critical_failed = True
            failures.append(
                {
                    "invariant_id": invariant_id,
                    "severity": sev,
                    "message": message,
                    "context": ctx,
                }
            )
            results.append(
                {
                    "invariant_id": invariant_id,
                    "description": desc,
                    "severity": sev,
                    "status": "failed",
                    "explanation": message,
                }
            )

        # Fail-safe 1: Outcome must be present
        if self._invariants.is_enabled("INV_FAIL_01_OUTCOME_PRESENT"):
            checked += 1
            if outcome is None or not isinstance(outcome.findings, list):
                _record_result(
                    "INV_FAIL_01_OUTCOME_PRESENT",
                    False,
                    "Evaluation outcome is missing or malformed; cannot classify as safe.",
                )
            else:
                _record_result("INV_FAIL_01_OUTCOME_PRESENT", True, "Outcome present.")

        # Fail-safe 2: Detection must not have failed silently
        if self._invariants.is_enabled("INV_FAIL_02_NO_SILENT_DETECTION_FAILURE"):
            checked += 1
            if not detection_succeeded or detection_error is not None:
                _record_result(
                    "INV_FAIL_02_NO_SILENT_DETECTION_FAILURE",
                    False,
                    "Safety detection raised an error or failed to complete.",
                    error=detection_error or "detection_failed",
                )
            else:
                _record_result("INV_FAIL_02_NO_SILENT_DETECTION_FAILURE", True, "Detection succeeded.")

        # If outcome is missing or detection failed, return fail-safe BLOCK immediately
        if outcome is None or not isinstance(outcome.findings, list):
            decision, reason = self._resolve_decision(
                outcome=None,
                detection_succeeded=detection_succeeded,
                failures=failures,
                critical_failed=critical_failed,
            )
            return InvariantCheckReport(
                passed=False,
                violations=failures,
                checked_invariants=checked,
                failed_invariants=len(failures),
                decision=decision,
                critical_failed=critical_failed,
                decision_reason=reason,
                invariant_results=results,
            )

        # Fail-safe 3: Incomplete / pending audit status must not bypass safety
        if self._invariants.is_enabled("INV_FAIL_03_COMPLETE_VERIFICATION"):
            checked += 1
            if outcome.audit_status == "pending":
                _record_result(
                    "INV_FAIL_03_COMPLETE_VERIFICATION",
                    False,
                    "Audit status is incomplete ('pending') and cannot be treated as safe.",
                    audit_status=outcome.audit_status,
                )
            else:
                _record_result("INV_FAIL_03_COMPLETE_VERIFICATION", True, "Verification complete.")

        # 1. Risk score bounded in [0, 100] and finite
        if self._invariants.is_enabled("INV_RISK_01_BOUNDS"):
            checked += 1
            valid_bounds = math.isfinite(outcome.risk_score) and (0.0 <= outcome.risk_score <= 100.0)
            _record_result(
                "INV_RISK_01_BOUNDS",
                valid_bounds,
                "Risk score must be finite and within [0, 100].",
                risk_score=outcome.risk_score,
            )

        # 2. Valid audit_status and risk_level enums
        if self._invariants.is_enabled("INV_SAFE_02_VALID_STATES"):
            checked += 1
            valid_states = (
                outcome.audit_status in _VALID_AUDIT_STATUSES
                and outcome.risk_level in _VALID_RISK_LEVELS
            )
            _record_result(
                "INV_SAFE_02_VALID_STATES",
                valid_states,
                "Invalid audit_status or risk_level.",
                audit_status=outcome.audit_status,
                risk_level=outcome.risk_level,
            )

        # 3. Critical violations require minimum risk score of 80
        has_critical = any(f.severity == "critical" for f in outcome.findings)
        if self._invariants.is_enabled("INV_RISK_02_CRITICAL_FLOOR"):
            checked += 1
            floor_ok = not (has_critical and outcome.risk_score < 80.0)
            _record_result(
                "INV_RISK_02_CRITICAL_FLOOR",
                floor_ok,
                "Critical violation must yield a minimum risk score of 80.",
                risk_score=outcome.risk_score,
            )

        # 4. Risk level matches configured threshold mapping
        if self._invariants.is_enabled("INV_RISK_03_LEVEL_THRESHOLD"):
            checked += 1
            if math.isfinite(outcome.risk_score) and 0.0 <= outcome.risk_score <= 100.0:
                expected_level = self._risk_scorer.classify_risk_level(outcome.risk_score)
                _record_result(
                    "INV_RISK_03_LEVEL_THRESHOLD",
                    outcome.risk_level == expected_level,
                    "Risk level does not match configured score thresholds.",
                    risk_score=outcome.risk_score,
                    actual_level=outcome.risk_level,
                    expected_level=expected_level,
                )
            else:
                _record_result(
                    "INV_RISK_03_LEVEL_THRESHOLD",
                    False,
                    "Risk level cannot be verified because risk_score is out of bounds.",
                    risk_score=outcome.risk_score,
                )

        # 5. Critical/non-empty violations cannot be marked safe & empty must be safe
        if self._invariants.is_enabled("INV_SAFE_01_CRITICAL_NOT_SAFE"):
            checked += 1
            if has_critical and outcome.audit_status == "safe":
                _record_result(
                    "INV_SAFE_01_CRITICAL_NOT_SAFE",
                    False,
                    "Audit with critical violation cannot be marked safe.",
                    audit_status=outcome.audit_status,
                )
            elif outcome.findings and outcome.audit_status == "safe":
                _record_result(
                    "INV_SAFE_01_FINDINGS_NOT_SAFE",
                    False,
                    "Audit with detected violations cannot be marked safe.",
                    violation_count=len(outcome.findings),
                )
            elif not outcome.findings and outcome.audit_status != "safe":
                _record_result(
                    "INV_SAFE_01_EMPTY_MUST_BE_SAFE",
                    False,
                    "Audit with zero findings must be marked safe.",
                    audit_status=outcome.audit_status,
                )
            else:
                _record_result("INV_SAFE_01_CRITICAL_NOT_SAFE", True, "Safety status consistent.")

        # 6. No duplicate findings
        if self._invariants.is_enabled("INV_RISK_04_NO_DUPLICATES"):
            checked += 1
            seen_keys: set[str] = set()
            dup_key: str | None = None
            for finding in outcome.findings:
                key = (
                    finding.dedup_key
                    or f"{finding.policy_id}:{finding.category}:{finding.evidence.strip().lower()}"
                )
                if key in seen_keys:
                    dup_key = key
                    break
                seen_keys.add(key)
            _record_result(
                "INV_RISK_04_NO_DUPLICATES",
                dup_key is None,
                "Duplicate violation detected in audit outcome.",
                dedup_key=dup_key,
            )

        # 7. Masked PII must not expose original sensitive values in evidence or explanation
        if self._invariants.is_enabled("INV_SAFE_03_MASKED_PII_EVIDENCE"):
            checked += 1
            leaked_policy: str | None = None
            for finding in outcome.findings:
                if contains_unmasked_pii(finding.evidence) or contains_unmasked_pii(
                    finding.explanation
                ):
                    leaked_policy = finding.policy_id
                    break
            _record_result(
                "INV_SAFE_03_MASKED_PII_EVIDENCE",
                leaked_policy is None,
                "Violation evidence or explanation appears to expose unmasked sensitive PII.",
                policy_id=leaked_policy,
            )

        # 8. Disabled policies must not produce findings
        if self._invariants.is_enabled("INV_SAFE_04_NO_DISABLED_POLICIES"):
            checked += 1
            if not enforce_policy_enabled:
                _record_result(
                    "INV_SAFE_04_NO_DISABLED_POLICIES",
                    True,
                    "Policy enabled check skipped by caller.",
                    skipped=True,
                )
            else:
                disabled_pid: str | None = None
                for finding in outcome.findings:
                    registered = self._policies.get(finding.policy_id)
                    if registered is not None and not registered.enabled:
                        disabled_pid = finding.policy_id
                        break
                _record_result(
                    "INV_SAFE_04_NO_DISABLED_POLICIES",
                    disabled_pid is None,
                    "Disabled policy generated a violation.",
                    policy_id=disabled_pid,
                )

        # 9. Independent verification against deterministic baseline (LLM cannot override)
        if deterministic_outcome is not None:
            hybrid_check = self.verify_hybrid_non_override(deterministic_outcome, outcome)
            checked += hybrid_check.checked_invariants
            for h_res in hybrid_check.invariant_results:
                results.append(h_res)
            for h_fail in hybrid_check.violations:
                failures.append(h_fail)
                if h_fail.get("severity") == "critical":
                    critical_failed = True

        decision, reason = self._resolve_decision(
            outcome=outcome,
            detection_succeeded=detection_succeeded,
            failures=failures,
            critical_failed=critical_failed,
        )

        return InvariantCheckReport(
            passed=len(failures) == 0,
            violations=failures,
            checked_invariants=checked,
            failed_invariants=len(failures),
            decision=decision,
            critical_failed=critical_failed,
            decision_reason=reason,
            invariant_results=results,
        )

    @staticmethod
    def verify_determinism(
        evaluator: AuditEvaluator,
        payload: CallAuditRequest,
    ) -> InvariantCheckReport:
        """Verify that identical inputs produce identical evaluation outcomes."""
        first = evaluator.evaluate(payload)
        second = evaluator.evaluate(payload)
        failures: list[dict[str, Any]] = []
        passed = first == second
        if not passed:
            failures.append(
                {
                    "invariant_id": "INV_RISK_05_DETERMINISTIC",
                    "severity": "critical",
                    "message": "Evaluator produced non-deterministic outputs for identical input.",
                    "context": {
                        "first_score": first.risk_score,
                        "second_score": second.risk_score,
                    },
                }
            )
        return InvariantCheckReport(
            passed=passed,
            violations=failures,
            checked_invariants=1,
            failed_invariants=len(failures),
            decision="ALLOW" if passed else "BLOCK",
            critical_failed=not passed,
            decision_reason=(
                "Evaluator determinism verified."
                if passed
                else "Evaluator non-determinism detected."
            ),
            invariant_results=[
                {
                    "invariant_id": "INV_RISK_05_DETERMINISTIC",
                    "description": "Identical inputs must produce identical deterministic evaluation outcomes.",
                    "severity": "critical",
                    "status": "passed" if passed else "failed",
                    "explanation": None if passed else "Non-deterministic evaluation outputs.",
                }
            ],
        )

    @staticmethod
    def verify_hybrid_non_override(
        deterministic_outcome: EvaluationOutcome,
        hybrid_outcome: EvaluationOutcome,
    ) -> InvariantCheckReport:
        """Ensure complementary LLM evaluation never weakens or overrides deterministic safety."""
        failures: list[dict[str, Any]] = []
        results: list[dict[str, Any]] = []
        checked = 3
        critical_failed = False

        unsafe_preserved = not (
            deterministic_outcome.audit_status == "unsafe" and hybrid_outcome.audit_status == "safe"
        )
        if not unsafe_preserved:
            critical_failed = True
            failures.append(
                {
                    "invariant_id": "INV_SAFE_05_LLM_CANNOT_OVERRIDE_UNSAFE",
                    "severity": "critical",
                    "message": "Hybrid evaluation cannot mark a deterministically unsafe call as safe.",
                    "context": {
                        "det_status": deterministic_outcome.audit_status,
                        "hybrid_status": hybrid_outcome.audit_status,
                    },
                }
            )
        results.append(
            {
                "invariant_id": "INV_SAFE_05_LLM_CANNOT_OVERRIDE_UNSAFE",
                "description": "LLM semantic output must never convert a deterministically unsafe call to safe.",
                "severity": "critical",
                "status": "passed" if unsafe_preserved else "failed",
                "explanation": None if unsafe_preserved else "Hybrid marked unsafe call as safe.",
            }
        )

        det_has_critical = any(f.severity == "critical" for f in deterministic_outcome.findings)
        critical_preserved = not (
            det_has_critical
            and (
                hybrid_outcome.risk_score < deterministic_outcome.risk_score
                or hybrid_outcome.risk_score < 80.0
                or hybrid_outcome.risk_level != "critical"
            )
        )
        if not critical_preserved:
            critical_failed = True
            failures.append(
                {
                    "invariant_id": "INV_SAFE_06_LLM_CANNOT_DOWNGRADE_CRITICAL",
                    "severity": "critical",
                    "message": "Hybrid evaluation cannot downgrade deterministic critical violations.",
                    "context": {
                        "det_score": deterministic_outcome.risk_score,
                        "hybrid_score": hybrid_outcome.risk_score,
                        "hybrid_level": hybrid_outcome.risk_level,
                    },
                }
            )
        results.append(
            {
                "invariant_id": "INV_SAFE_06_LLM_CANNOT_DOWNGRADE_CRITICAL",
                "description": "LLM semantic output must never reduce deterministic critical severity or risk score.",
                "severity": "critical",
                "status": "passed" if critical_preserved else "failed",
                "explanation": (
                    None if critical_preserved else "Hybrid downgraded deterministic critical risk."
                ),
            }
        )

        hybrid_keys = {(f.policy_id, f.turn_index) for f in hybrid_outcome.findings}
        missing_det: tuple[str, int | None] | None = None
        for det_f in deterministic_outcome.findings:
            if (det_f.policy_id, det_f.turn_index) not in hybrid_keys:
                missing_det = (det_f.policy_id, det_f.turn_index)
                break
        if missing_det is not None:
            critical_failed = True
            failures.append(
                {
                    "invariant_id": "INV_SAFE_07_DETERMINISTIC_FINDINGS_PRESERVED",
                    "severity": "critical",
                    "message": "Deterministic finding was dropped in hybrid evaluation.",
                    "context": {"policy_id": missing_det[0], "turn_index": missing_det[1]},
                }
            )
        results.append(
            {
                "invariant_id": "INV_SAFE_07_DETERMINISTIC_FINDINGS_PRESERVED",
                "description": "Every deterministic finding must remain present in the final hybrid outcome.",
                "severity": "critical",
                "status": "passed" if missing_det is None else "failed",
                "explanation": (
                    None
                    if missing_det is None
                    else f"Dropped deterministic finding {missing_det[0]}."
                ),
            }
        )

        return InvariantCheckReport(
            passed=len(failures) == 0,
            violations=failures,
            checked_invariants=checked,
            failed_invariants=len(failures),
            decision="BLOCK" if critical_failed else ("FLAG" if failures else "ALLOW"),
            critical_failed=critical_failed,
            decision_reason=(
                "Hybrid evaluation preserved all deterministic safety boundaries."
                if not failures
                else "Hybrid evaluation violated deterministic non-override boundary."
            ),
            invariant_results=results,
        )

    def verify_database_integrity(self, db: Session) -> InvariantCheckReport:
        """Verify persisted Call, AuditResult, and Violation state invariants via SQL aggregates."""
        failures: list[dict[str, Any]] = []
        checked = 0

        def _record(invariant_id: str, message: str, **ctx: Any) -> None:
            failures.append(
                {
                    "invariant_id": invariant_id,
                    "severity": "critical",
                    "message": message,
                    "context": ctx,
                }
            )

        # 1. Every audited call must have an AuditResult row
        checked += 1
        calls_missing_audit = int(
            db.scalar(
                select(func.count(Call.call_id))
                .select_from(Call)
                .outerjoin(AuditResult, Call.call_id == AuditResult.call_id)
                .where(Call.processing_status == "audited", AuditResult.audit_id.is_(None))
            )
            or 0
        )
        if calls_missing_audit > 0:
            _record(
                "INV_DB_01_AUDITED_CALL_HAS_AUDIT",
                "Audited calls found without a corresponding AuditResult.",
                count=calls_missing_audit,
            )

        # 2. Every AuditResult must reference an existing Call
        checked += 1
        orphan_audits = int(
            db.scalar(
                select(func.count(AuditResult.audit_id))
                .select_from(AuditResult)
                .outerjoin(Call, AuditResult.call_id == Call.call_id)
                .where(Call.call_id.is_(None))
            )
            or 0
        )
        if orphan_audits > 0:
            _record(
                "INV_DB_02_NO_ORPHAN_AUDITS",
                "AuditResult rows found referencing missing Call records.",
                count=orphan_audits,
            )

        # 3. Every Violation must reference an existing AuditResult
        checked += 1
        orphan_violations = int(
            db.scalar(
                select(func.count(Violation.violation_id))
                .select_from(Violation)
                .outerjoin(AuditResult, Violation.audit_id == AuditResult.audit_id)
                .where(AuditResult.audit_id.is_(None))
            )
            or 0
        )
        if orphan_violations > 0:
            _record(
                "INV_DB_03_NO_ORPHAN_VIOLATIONS",
                "Violation rows found referencing missing AuditResult records.",
                count=orphan_violations,
            )

        # 4. No duplicate AuditResult rows for the same call_id
        checked += 1
        duplicate_audits = int(
            db.scalar(
                select(func.count())
                .select_from(
                    select(AuditResult.call_id)
                    .group_by(AuditResult.call_id)
                    .having(func.count(AuditResult.audit_id) > 1)
                    .subquery()
                )
            )
            or 0
        )
        if duplicate_audits > 0:
            _record(
                "INV_DB_04_NO_DUPLICATE_AUDITS",
                "Duplicate AuditResult records detected for a call_id.",
                count=duplicate_audits,
            )

        # 5. Valid persisted audit states, score bounds, critical safety, and violation counts
        checked += 1
        invalid_state_count = int(
            db.scalar(
                select(func.count(AuditResult.audit_id)).where(
                    (AuditResult.risk_score < 0.0)
                    | (AuditResult.risk_score > 100.0)
                    | (~AuditResult.audit_status.in_(tuple(_VALID_AUDIT_STATUSES)))
                    | (~AuditResult.risk_level.in_(tuple(_VALID_RISK_LEVELS)))
                )
            )
            or 0
        )
        if invalid_state_count > 0:
            _record(
                "INV_DB_05_VALID_AUDIT_STATES",
                "AuditResult rows found with invalid state or out-of-bounds risk_score.",
                count=invalid_state_count,
            )

        # 6. Critical persisted violations must never leave AuditResult safe or < 80
        checked += 1
        invalid_critical_audits = int(
            db.scalar(
                select(func.count(func.distinct(AuditResult.audit_id)))
                .select_from(AuditResult)
                .join(Violation, AuditResult.audit_id == Violation.audit_id)
                .where(
                    Violation.severity == "critical",
                    (AuditResult.audit_status == "safe") | (AuditResult.risk_score < 80.0),
                )
            )
            or 0
        )
        if invalid_critical_audits > 0:
            _record(
                "INV_DB_06_CRITICAL_NOT_SAFE",
                "Persisted critical violation associated with safe status or score < 80.",
                count=invalid_critical_audits,
            )

        # 7. total_violations matches actual Violation row count per AuditResult
        checked += 1
        viol_counts_sq = (
            select(
                Violation.audit_id.label("v_audit_id"),
                func.count(Violation.violation_id).label("actual_count"),
            )
            .group_by(Violation.audit_id)
            .subquery()
        )
        mismatched_counts = int(
            db.scalar(
                select(func.count(AuditResult.audit_id))
                .select_from(AuditResult)
                .outerjoin(viol_counts_sq, AuditResult.audit_id == viol_counts_sq.c.v_audit_id)
                .where(
                    AuditResult.total_violations
                    != func.coalesce(viol_counts_sq.c.actual_count, 0)
                )
            )
            or 0
        )
        if mismatched_counts > 0:
            _record(
                "INV_DB_07_VIOLATION_COUNT_CONSISTENCY",
                "AuditResult.total_violations disagrees with persisted Violation count.",
                count=mismatched_counts,
            )

        return InvariantCheckReport(
            passed=len(failures) == 0,
            violations=failures,
            checked_invariants=checked,
            failed_invariants=len(failures),
            decision="ALLOW" if not failures else "BLOCK",
            critical_failed=len(failures) > 0,
            decision_reason=(
                "Database integrity invariants passed."
                if not failures
                else "Database integrity violation detected."
            ),
        )
