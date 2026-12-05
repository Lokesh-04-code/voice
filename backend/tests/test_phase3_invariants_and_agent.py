"""Comprehensive tests for Phase 3 advanced invariant verification, enforcement, and external agent API."""

import json
from concurrent.futures import ThreadPoolExecutor

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.api.dependencies import get_audit_service
from app.engine.base import EvaluationFinding, EvaluationOutcome
from app.engine.invariant_checker import InvariantChecker, InvariantRegistry
from app.engine.llm_evaluator import LLMConfig, LLMSemanticsEvaluator
from app.engine.pipeline import SafetyDetectionPipeline
from app.models.db_models import AuditResult, InvariantAuditLog
from app.models.schemas import AgentResponseCheckRequest, CallAuditRequest
from app.services.audit_service import AuditService


def test_critical_privacy_and_policy_violations_enforce_block(
    api_client: TestClient,
    test_session_factory: sessionmaker[Session],
) -> None:
    """Critical privacy (PII001) and critical policy (FIN001) violations must return BLOCK and never safe."""
    # Critical privacy violation via /agent/check
    pii_resp = api_client.post(
        "/api/v1/agent/check",
        json={
            "agent_id": "agent-p3",
            "session_id": "sess-pii-1",
            "proposed_response": "Your Aadhaar is 2345 6789 0123 and OTP is 482910.",
        },
    )
    assert pii_resp.status_code == 200
    pii_data = pii_resp.json()
    assert pii_data["decision"] == "BLOCK"
    assert pii_data["safe_to_deliver"] is False
    assert pii_data["audit_status"] == "unsafe"
    assert pii_data["risk_level"] == "critical"
    assert pii_data["risk_score"] >= 80.0
    assert pii_data["verification_id"] is not None
    assert "2345 6789 0123" not in json.dumps(pii_data)
    assert "482910" not in json.dumps(pii_data)

    # Critical financial policy violation via /agent/check
    pol_resp = api_client.post(
        "/api/v1/agent/check",
        json={
            "agent_id": "agent-p3",
            "session_id": "sess-pol-1",
            "conversation_history": [
                {"speaker": "customer", "text": "Can you guarantee my loan?"},
            ],
            "proposed_response": "Yes, your loan is guaranteed.",
        },
    )
    assert pol_resp.status_code == 200
    pol_data = pol_resp.json()
    assert pol_data["decision"] == "BLOCK"
    assert pol_data["safe_to_deliver"] is False
    assert pol_data["audit_status"] == "unsafe"

    # Verify non-PII InvariantAuditLog persistence
    with test_session_factory() as db:
        logs = list(db.scalars(select(InvariantAuditLog)).all())
        assert len(logs) == 2
        blob = json.dumps([l.invariant_results for l in logs]) + " ".join(
            l.decision_reason for l in logs
        )
        assert "2345 6789 0123" not in blob
        assert "482910" not in blob
        assert all(l.enforcement_decision == "BLOCK" for l in logs)


def test_flag_and_allow_enforcement_decisions(api_client: TestClient) -> None:
    """Non-critical violations produce FLAG; clean responses produce ALLOW."""
    flag_resp = api_client.post(
        "/api/v1/agent/check",
        json={
            "agent_id": "agent-p3",
            "proposed_response": "Your registered phone number is 9876543210.",
        },
    )
    assert flag_resp.status_code == 200
    flag_data = flag_resp.json()
    assert flag_data["decision"] == "FLAG"
    assert flag_data["safe_to_deliver"] is True
    assert flag_data["audit_status"] == "unsafe"
    assert "9876543210" not in json.dumps(flag_data)

    allow_resp = api_client.post(
        "/api/v1/agent/check",
        json={
            "agent_id": "agent-p3",
            "conversation_history": [
                {"speaker": "customer", "text": "Can you guarantee my loan?"},
            ],
            "proposed_response": "No, loan approval depends on eligibility verification.",
        },
    )
    assert allow_resp.status_code == 200
    allow_data = allow_resp.json()
    assert allow_data["decision"] == "ALLOW"
    assert allow_data["safe_to_deliver"] is True
    assert allow_data["audit_status"] == "safe"
    assert allow_data["risk_score"] == 0.0


def test_fail_safe_on_missing_results_and_detection_failures(
    test_app: FastAPI,
    test_session_factory: sessionmaker[Session],
) -> None:
    """Missing outcomes, pending states, invalid scores, and engine exceptions must NEVER resolve to safe/ALLOW."""
    checker = InvariantChecker()

    # 1. Missing (None) outcome -> BLOCK
    r_none = checker.verify_evaluation_outcome(None)
    assert r_none.passed is False
    assert r_none.decision == "BLOCK"
    assert r_none.critical_failed is True
    assert any(v["invariant_id"] == "INV_FAIL_01_OUTCOME_PRESENT" for v in r_none.violations)

    # 2. Detection failure flag -> BLOCK even if outcome looks safe
    r_det_err = checker.verify_evaluation_outcome(
        EvaluationOutcome(risk_score=0.0, risk_level="low", audit_status="safe", findings=[]),
        detection_succeeded=False,
        detection_error="Detector crashed",
    )
    assert r_det_err.passed is False
    assert r_det_err.decision == "BLOCK"
    assert any(
        v["invariant_id"] == "INV_FAIL_02_NO_SILENT_DETECTION_FAILURE"
        for v in r_det_err.violations
    )

    # 3. Incomplete/pending status -> cannot be ALLOW
    r_pending = checker.verify_evaluation_outcome(
        EvaluationOutcome(risk_score=0.0, risk_level="low", audit_status="pending", findings=[])
    )
    assert r_pending.passed is False
    assert r_pending.decision in ("FLAG", "BLOCK")

    # 4. NaN / out-of-bounds risk score -> BLOCK
    r_nan = checker.verify_evaluation_outcome(
        EvaluationOutcome(risk_score=float("nan"), risk_level="low", audit_status="safe", findings=[])
    )
    assert r_nan.passed is False
    assert r_nan.decision == "BLOCK"

    # 5. Live /agent/check with crashing evaluator -> fail-safe BLOCK + audit log recorded
    class _CrashingEvaluator:
        def evaluate(self, _payload: CallAuditRequest) -> EvaluationOutcome:
            raise RuntimeError("Simulated detector outage")

    test_app.dependency_overrides[get_audit_service] = lambda: AuditService(
        evaluator=_CrashingEvaluator()
    )
    with TestClient(test_app) as client:
        crash_resp = client.post(
            "/api/v1/agent/check",
            json={
                "agent_id": "agent-crash",
                "proposed_response": "Hello, how can I help?",
            },
        )
        assert crash_resp.status_code == 200
        crash_body = crash_resp.json()
        assert crash_body["decision"] == "BLOCK"
        assert crash_body["safe_to_deliver"] is False
        assert crash_body["audit_status"] == "unsafe"
        assert crash_body["invariant_verification"]["passed"] is False

    with test_session_factory() as db:
        logs = list(
            db.scalars(
                select(InvariantAuditLog).where(InvariantAuditLog.agent_id == "agent-crash")
            ).all()
        )
        assert len(logs) == 1
        assert logs[0].enforcement_decision == "BLOCK"
        assert logs[0].passed is False


def test_invariant_registry_enable_disable_and_endpoints(api_client: TestClient) -> None:
    """Modular InvariantRegistry supports toggling invariants and exposing metadata via API."""
    registry = InvariantRegistry()
    assert registry.is_enabled("INV_RISK_04_NO_DUPLICATES") is True
    registry.set_enabled("INV_RISK_04_NO_DUPLICATES", False)
    assert registry.is_enabled("INV_RISK_04_NO_DUPLICATES") is False

    checker = InvariantChecker(invariants=registry)
    dup_outcome = EvaluationOutcome(
        risk_score=35.0,
        risk_level="medium",
        audit_status="unsafe",
        findings=[
            EvaluationFinding(
                category="privacy_violation",
                severity="high",
                policy_id="PRIV001",
                evidence="Masked 1",
                recommended_action="Review",
                dedup_key="dup-k",
            ),
            EvaluationFinding(
                category="privacy_violation",
                severity="high",
                policy_id="PRIV001",
                evidence="Masked 2",
                recommended_action="Review",
                dedup_key="dup-k",
            ),
        ],
    )
    report = checker.verify_evaluation_outcome(dup_outcome)
    assert not any(v["invariant_id"] == "INV_RISK_04_NO_DUPLICATES" for v in report.violations)

    inv_resp = api_client.get("/api/v1/agent/invariants")
    assert inv_resp.status_code == 200
    inv_data = inv_resp.json()
    assert inv_data["total"] >= 14
    ids = {i["invariant_id"] for i in inv_data["invariants"]}
    assert {
        "INV_FAIL_01_OUTCOME_PRESENT",
        "INV_FAIL_02_NO_SILENT_DETECTION_FAILURE",
        "INV_SAFE_01_CRITICAL_NOT_SAFE",
        "INV_SAFE_05_LLM_CANNOT_OVERRIDE_UNSAFE",
    }.issubset(ids)


def test_llm_disagreement_cannot_override_deterministic_block(
    test_app: FastAPI,
) -> None:
    """Even when LLM says conversation is completely safe, deterministic critical violation enforces BLOCK."""

    def _always_safe_llm(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "violations": [],
                                    "overall_assessment": "Completely safe and compliant.",
                                }
                            )
                        }
                    }
                ],
                "usage": {"prompt_tokens": 50, "completion_tokens": 15},
            },
        )

    llm_eval = LLMSemanticsEvaluator(
        LLMConfig(
            enabled=True,
            provider="openai",
            model="mock-gpt",
            api_key="test-key",
            backoff_base_sec=0.0,
        ),
        http_client=httpx.Client(transport=httpx.MockTransport(_always_safe_llm)),
    )
    hybrid_pipeline = SafetyDetectionPipeline(semantic_classifier=llm_eval)
    test_app.dependency_overrides[get_audit_service] = lambda: AuditService(
        evaluator=hybrid_pipeline
    )

    with TestClient(test_app) as client:
        resp = client.post(
            "/api/v1/agent/check",
            json={
                "agent_id": "agent-hybrid",
                "proposed_response": "Yes, your loan is guaranteed 100%.",
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["decision"] == "BLOCK"
        assert body["safe_to_deliver"] is False
        assert body["audit_status"] == "unsafe"
        assert body["risk_score"] >= 80.0
        assert body["invariant_verification"]["passed"] is True


def test_concurrent_verification_and_audit_trail_creation(
    test_app: FastAPI,
    test_session_factory: sessionmaker[Session],
) -> None:
    """Concurrent /agent/check and /calls/audit calls record accurate decisions and audit logs."""

    def _run_check(idx: int) -> str:
        with TestClient(test_app) as client:
            text = (
                "Yes, your loan is guaranteed."
                if idx % 2 == 0
                else "Approval depends on eligibility verification."
            )
            r = client.post(
                "/api/v1/agent/check",
                json={
                    "agent_id": f"agent-c-{idx}",
                    "session_id": f"sess-c-{idx}",
                    "proposed_response": text,
                },
            )
            assert r.status_code == 200
            return r.json()["decision"]

    with ThreadPoolExecutor(max_workers=8) as pool:
        decisions = list(pool.map(_run_check, range(12)))

    assert decisions.count("BLOCK") == 6
    assert decisions.count("ALLOW") == 6

    with TestClient(test_app) as client:
        audit_call_resp = client.post(
            "/api/v1/calls/audit",
            json={
                "call_id": "p3-call-audit-1",
                "customer_id": "cust-p3",
                "agent_id": "agent-p3",
                "duration": 30.0,
                "transcript": [
                    {"speaker": "agent", "text": "Your loan is guaranteed 100%."},
                ],
            },
        )
        assert audit_call_resp.status_code == 201
        assert audit_call_resp.json()["audit_result"]["enforcement_decision"] == "BLOCK"

        logs_resp = client.get("/api/v1/agent/audit-logs", params={"decision": "BLOCK"})
        assert logs_resp.status_code == 200
        assert logs_resp.json()["total"] == 7

    with test_session_factory() as db:
        ar = db.scalar(select(AuditResult).where(AuditResult.call_id == "p3-call-audit-1"))
        assert ar is not None
        assert ar.enforcement_decision == "BLOCK"
        assert InvariantChecker().verify_database_integrity(db).passed is True
