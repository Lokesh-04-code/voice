"""Formal invariant verification framework for VoiceGuard AI."""

import math
import re
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engine.base import AuditEvaluator, EvaluationOutcome
from app.engine.pii_detector import luhn_check
from app.engine.policies import PolicyRegistry
from app.engine.risk_scorer import RiskScorer
from app.models.db_models import AuditResult, Call, Violation
from app.models.schemas import CallAuditRequest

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


def contains_unmasked_pii(text: str) -> bool:
    """Return True if text appears to contain unmasked sensitive personal data."""
    if _UNMASKED_AADHAAR_RE.search(text) or _UNMASKED_PAN_RE.search(text):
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
class InvariantCheckReport:
    """Structured result emitted by InvariantChecker."""

    passed: bool
    violations: list[dict[str, Any]] = field(default_factory=list)
    checked_invariants: int = 0
    failed_invariants: int = 0

    def to_dict(self) -> dict[str, Any]:
        """Serialize report into the canonical invariant verification JSON shape."""
        return {
            "passed": self.passed,
            "violations": self.violations,
            "checked_invariants": self.checked_invariants,
            "failed_invariants": self.failed_invariants,
        }


class InvariantChecker:
    """Verifies risk-score, safety, determinism, and database state invariants."""

    def __init__(
        self,
        *,
        policies: PolicyRegistry | None = None,
        risk_scorer: RiskScorer | None = None,
    ) -> None:
        self._policies = policies or PolicyRegistry()
        self._risk_scorer = risk_scorer or RiskScorer(policies=self._policies)

    def verify_evaluation_outcome(
        self,
        outcome: EvaluationOutcome,
        *,
        enforce_policy_enabled: bool = True,
    ) -> InvariantCheckReport:
        """Verify all in-memory risk-score and safety invariants on an EvaluationOutcome."""
        failures: list[dict[str, Any]] = []
        checked = 0

        def _record(invariant_id: str, message: str, **ctx: Any) -> None:
            failures.append(
                {
                    "invariant_id": invariant_id,
                    "message": message,
                    "context": ctx,
                }
            )

        # 1. Risk score bounded in [0, 100] and finite
        checked += 1
        if not math.isfinite(outcome.risk_score) or not (0.0 <= outcome.risk_score <= 100.0):
            _record(
                "INV_RISK_01_BOUNDS",
                "Risk score must be finite and within [0, 100].",
                risk_score=outcome.risk_score,
            )

        # 2. Valid audit_status and risk_level enums
        checked += 1
        if outcome.audit_status not in _VALID_AUDIT_STATUSES or outcome.risk_level not in _VALID_RISK_LEVELS:
            _record(
                "INV_SAFE_02_VALID_STATES",
                "Invalid audit_status or risk_level.",
                audit_status=outcome.audit_status,
                risk_level=outcome.risk_level,
            )

        # 3. Critical violations require minimum risk score of 80
        has_critical = any(f.severity == "critical" for f in outcome.findings)
        checked += 1
        if has_critical and outcome.risk_score < 80.0:
            _record(
                "INV_RISK_02_CRITICAL_FLOOR",
                "Critical violation must yield a minimum risk score of 80.",
                risk_score=outcome.risk_score,
            )

        # 4. Risk level matches configured threshold mapping
        checked += 1
        if math.isfinite(outcome.risk_score) and 0.0 <= outcome.risk_score <= 100.0:
            expected_level = self._risk_scorer.classify_risk_level(outcome.risk_score)
            if outcome.risk_level != expected_level:
                _record(
                    "INV_RISK_03_LEVEL_THRESHOLD",
                    "Risk level does not match configured score thresholds.",
                    risk_score=outcome.risk_score,
                    actual_level=outcome.risk_level,
                    expected_level=expected_level,
                )

        # 5. Critical violations cannot be marked safe & empty/non-empty status consistency
        checked += 1
        if has_critical and outcome.audit_status == "safe":
            _record(
                "INV_SAFE_01_CRITICAL_NOT_SAFE",
                "Audit with critical violation cannot be marked safe.",
                audit_status=outcome.audit_status,
            )
        elif outcome.findings and outcome.audit_status == "safe":
            _record(
                "INV_SAFE_01_FINDINGS_NOT_SAFE",
                "Audit with detected violations cannot be marked safe.",
                violation_count=len(outcome.findings),
            )
        elif not outcome.findings and outcome.audit_status != "safe":
            _record(
                "INV_SAFE_01_EMPTY_MUST_BE_SAFE",
                "Audit with zero findings must be marked safe.",
                audit_status=outcome.audit_status,
            )

        # 6. No duplicate findings
        checked += 1
        seen_keys: set[str] = set()
        for finding in outcome.findings:
            key = (
                finding.dedup_key
                or f"{finding.policy_id}:{finding.category}:{finding.evidence.strip().lower()}"
            )
            if key in seen_keys:
                _record(
                    "INV_RISK_04_NO_DUPLICATES",
                    "Duplicate violation detected in audit outcome.",
                    dedup_key=key,
                )
                break
            seen_keys.add(key)

        # 7. Masked PII must not expose original sensitive values in evidence
        checked += 1
        for finding in outcome.findings:
            if contains_unmasked_pii(finding.evidence):
                _record(
                    "INV_SAFE_03_MASKED_PII_EVIDENCE",
                    "Violation evidence appears to expose unmasked sensitive PII.",
                    policy_id=finding.policy_id,
                )
                break

        # 8. Disabled policies must not produce findings
        checked += 1
        if enforce_policy_enabled:
            for finding in outcome.findings:
                registered = self._policies.get(finding.policy_id)
                if registered is not None and not registered.enabled:
                    _record(
                        "INV_SAFE_04_NO_DISABLED_POLICIES",
                        "Disabled policy generated a violation.",
                        policy_id=finding.policy_id,
                    )
                    break

        return InvariantCheckReport(
            passed=len(failures) == 0,
            violations=failures,
            checked_invariants=checked,
            failed_invariants=len(failures),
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
        if first != second:
            failures.append(
                {
                    "invariant_id": "INV_RISK_05_DETERMINISTIC",
                    "message": "Evaluator produced non-deterministic outputs for identical input.",
                    "context": {
                        "first_score": first.risk_score,
                        "second_score": second.risk_score,
                    },
                }
            )
        return InvariantCheckReport(
            passed=len(failures) == 0,
            violations=failures,
            checked_invariants=1,
            failed_invariants=len(failures),
        )

    def verify_database_integrity(self, db: Session) -> InvariantCheckReport:
        """Verify persisted Call, AuditResult, and Violation state invariants via SQL aggregates."""
        failures: list[dict[str, Any]] = []
        checked = 0

        def _record(invariant_id: str, message: str, **ctx: Any) -> None:
            failures.append(
                {
                    "invariant_id": invariant_id,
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
        )
