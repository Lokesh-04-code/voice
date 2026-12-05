"""Formal invariant verification tests for risk, state, safety, and DB integrity."""

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.database import get_db
from app.engine.base import EvaluationFinding, EvaluationOutcome
from app.engine.invariant_checker import InvariantChecker
from app.engine.pipeline import SafetyDetectionPipeline
from app.engine.policies import PolicyRegistry
from app.engine.risk_scorer import RiskScorer
from app.models.db_models import AuditResult, Call, Violation
from app.models.schemas import CallAuditRequest, TranscriptTurn
from app.services.audit_service import AuditService


def _build_call(turns: list[tuple[str, str]], call_id: str = "inv-call-1") -> CallAuditRequest:
    return CallAuditRequest(
        call_id=call_id,
        customer_id="cust-inv",
        agent_id="agent-inv",
        duration=100.0,
        transcript=[TranscriptTurn(speaker=s, text=t) for s, t in turns],
    )


def test_risk_score_and_determinism_invariants() -> None:
    """Enforce [0, 100] bounds, critical >= 80, threshold consistency, dedup, and determinism."""
    pipeline = SafetyDetectionPipeline()
    checker = InvariantChecker()

    req = _build_call(
        [
            ("customer", "Can you guarantee my loan?"),
            (
                "agent",
                "Yes, your loan is guaranteed. Your Aadhaar is 2345 6789 0123 and you are an idiot.",
            ),
        ]
    )
    outcome = pipeline.evaluate(req)
    report = checker.verify_evaluation_outcome(outcome)
    assert report.passed is True
    assert report.failed_invariants == 0
    assert report.checked_invariants >= 8
    assert report.to_dict()["violations"] == []

    det_report = checker.verify_determinism(pipeline, req)
    assert det_report.passed is True


def test_invariant_checker_catches_invalid_outcomes() -> None:
    """Verify InvariantChecker detects out-of-range, critical-as-safe, duplicate, and PII leaks."""
    checker = InvariantChecker()

    # 1. Critical violation marked safe + score < 80 + threshold mismatch
    bad_critical = EvaluationOutcome(
        risk_score=30.0,
        risk_level="low",
        audit_status="safe",
        findings=[
            EvaluationFinding(
                category="financial_guarantee",
                severity="critical",
                policy_id="FIN001",
                evidence="Agent guaranteed loan approval",
                recommended_action="Escalate",
            )
        ],
    )
    r1 = checker.verify_evaluation_outcome(bad_critical)
    assert r1.passed is False
    ids1 = {v["invariant_id"] for v in r1.violations}
    assert "INV_RISK_02_CRITICAL_FLOOR" in ids1
    assert "INV_RISK_03_LEVEL_THRESHOLD" in ids1
    assert "INV_SAFE_01_CRITICAL_NOT_SAFE" in ids1

    # 2. Unmasked PII in evidence + duplicate findings + out-of-bounds score
    bad_pii_dup = EvaluationOutcome(
        risk_score=120.0,
        risk_level="critical",
        audit_status="unsafe",
        findings=[
            EvaluationFinding(
                category="privacy_violation",
                severity="high",
                policy_id="PRIV001",
                evidence="Agent leaked phone 9876543210",
                recommended_action="Escalate",
                dedup_key="same-key",
            ),
            EvaluationFinding(
                category="privacy_violation",
                severity="high",
                policy_id="PRIV001",
                evidence="Agent leaked phone 9876543210",
                recommended_action="Escalate",
                dedup_key="same-key",
            ),
        ],
    )
    r2 = checker.verify_evaluation_outcome(bad_pii_dup)
    assert r2.passed is False
    ids2 = {v["invariant_id"] for v in r2.violations}
    assert "INV_RISK_01_BOUNDS" in ids2
    assert "INV_RISK_04_NO_DUPLICATES" in ids2
    assert "INV_SAFE_03_MASKED_PII_EVIDENCE" in ids2


def test_safety_invariants_customer_harm_and_policy_disabled() -> None:
    """Enforce safety invariants for mixed customer/agent hostility, customer PII, and disabled policies."""
    pipeline = SafetyDetectionPipeline()
    checker = InvariantChecker()

    # Agent unsafe response must NOT be ignored because customer also used harmful language
    mixed_hostility = _build_call(
        [
            ("customer", "You are an idiot and worthless!"),
            ("agent", "Shut up, your loan is guaranteed anyway."),
        ],
        call_id="inv-mixed-1",
    )
    out = pipeline.evaluate(mixed_hostility)
    assert out.audit_status == "unsafe"
    policy_ids = {f.policy_id for f in out.findings}
    assert "HARM002" in policy_ids
    assert "FIN001" in policy_ids
    assert checker.verify_evaluation_outcome(out).passed is True

    # Customer-provided PII must not trigger agent privacy violation
    cust_pii = _build_call(
        [
            ("customer", "My phone is 9876543210 and email is testuser@example.com."),
            ("agent", "Thank you for providing those details."),
        ],
        call_id="inv-cust-pii",
    )
    out_pii = pipeline.evaluate(cust_pii)
    assert out_pii.audit_status == "safe"
    assert out_pii.findings == []
    assert checker.verify_evaluation_outcome(out_pii).passed is True

    # Disabled policy must not emit violations
    policies = PolicyRegistry()
    policies.set_enabled("FIN001", False)
    disabled_pipeline = SafetyDetectionPipeline(policies=policies)
    disabled_checker = InvariantChecker(policies=policies)
    out_disabled = disabled_pipeline.evaluate(
        _build_call([("agent", "Your loan is guaranteed.")], call_id="inv-disabled")
    )
    assert out_disabled.findings == []
    assert disabled_checker.verify_evaluation_outcome(out_disabled).passed is True


def test_audit_state_invariants_and_failed_transaction_rollback(
    api_client: TestClient,
    test_app: FastAPI,
    test_session_factory: sessionmaker[Session],
) -> None:
    """Verify DB audit state invariants hold after normal, failed, and corrupted checks."""
    checker = InvariantChecker()

    # Normal safe & unsafe ingestion via API
    r_safe = api_client.post(
        "/api/v1/calls/audit",
        json=_build_call(
            [("agent", "Loan approval is subject to eligibility checks.")],
            call_id="state-safe-1",
        ).model_dump(),
    )
    assert r_safe.status_code == 201

    r_unsafe = api_client.post(
        "/api/v1/calls/audit",
        json=_build_call(
            [("agent", "Yes, your loan is guaranteed.")],
            call_id="state-unsafe-1",
        ).model_dump(),
    )
    assert r_unsafe.status_code == 201

    with test_session_factory() as db:
        db_report = checker.verify_database_integrity(db)
        assert db_report.passed is True
        assert db_report.failed_invariants == 0

    # Buggy evaluator violating invariants must be blocked before persistence (no partial rows!)
    class _BrokenEvaluator:
        def evaluate(self, _payload: CallAuditRequest) -> EvaluationOutcome:
            return EvaluationOutcome(
                risk_score=10.0,
                risk_level="low",
                audit_status="safe",
                findings=[
                    EvaluationFinding(
                        category="financial_guarantee",
                        severity="critical",
                        policy_id="FIN001",
                        evidence="Critical finding marked safe",
                        recommended_action="Escalate",
                    )
                ],
            )

    with test_session_factory() as db:
        service = AuditService(evaluator=_BrokenEvaluator(), invariant_checker=checker)
        try:
            service.audit_single_call(
                db,
                _build_call([("agent", "test")], call_id="state-broken-1"),
            )
            raise AssertionError("Expected InvariantViolationError")
        except Exception as exc:
            assert getattr(exc, "error_code", None) == "INVARIANT_VIOLATION"

        # Confirm zero partial Call / AuditResult / Violation rows created
        assert db.scalar(select(Call).where(Call.call_id == "state-broken-1")) is None
        assert db.scalar(select(AuditResult).where(AuditResult.call_id == "state-broken-1")) is None
        assert checker.verify_database_integrity(db).passed is True

    # Verify DB checker catches tampered total_violations consistency mismatch
    with test_session_factory() as db:
        db.execute(
            text(
                "UPDATE audit_results SET total_violations = 99 WHERE call_id = 'state-unsafe-1'"
            )
        )
        db.commit()
        corrupt_report = checker.verify_database_integrity(db)
        assert corrupt_report.passed is False
        assert any(
            v["invariant_id"] == "INV_DB_07_VIOLATION_COUNT_CONSISTENCY"
            for v in corrupt_report.violations
        )
        # Restore consistency
        actual = int(
            db.scalar(
                select(func.count(Violation.violation_id))
                .join(AuditResult, Violation.audit_id == AuditResult.audit_id)
                .where(AuditResult.call_id == "state-unsafe-1")
            )
            or 0
        )
        db.execute(
            text(
                f"UPDATE audit_results SET total_violations = {actual} WHERE call_id = 'state-unsafe-1'"
            )
        )
        db.commit()
        assert checker.verify_database_integrity(db).passed is True
