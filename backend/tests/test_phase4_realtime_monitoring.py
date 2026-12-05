"""Phase 4 tests for real-time WebSocket monitoring, pre-delivery enforcement, and alerts."""

from __future__ import annotations

import time
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError
from starlette.websockets import WebSocketDisconnect

from app.api.dependencies import get_realtime_service
from app.config import Settings, get_settings
from app.database import get_db
from app.engine.base import AuditEvaluator, EvaluationFinding, EvaluationOutcome
from app.engine.pipeline import SafetyDetectionPipeline
from app.models.schemas import CallAuditRequest
from app.services.realtime_service import RealtimeMonitoringService


class _CrashingEvaluator(AuditEvaluator):
    def evaluate(self, payload: CallAuditRequest) -> EvaluationOutcome:
        raise RuntimeError("Simulated pipeline failure")


class _SlowEvaluator(AuditEvaluator):
    def evaluate(self, payload: CallAuditRequest) -> EvaluationOutcome:
        time.sleep(0.3)
        return EvaluationOutcome(
            audit_status="safe",
            risk_score=0.0,
            risk_level="low",
            findings=[],
        )


class _DisagreeingLLMEvaluator(AuditEvaluator):
    """Simulates deterministic critical violation alongside an optimistic safe outcome."""

    def evaluate(self, payload: CallAuditRequest) -> EvaluationOutcome:
        return EvaluationOutcome(
            audit_status="safe",
            risk_score=5.0,
            risk_level="low",
            findings=[
                EvaluationFinding(
                    category="privacy_leak",
                    severity="critical",
                    evidence="SSN: [REDACTED_SSN]",
                    policy_id="POL-PRIV-001",
                    recommended_action="block",
                    explanation="Deterministic detector caught critical PII leak despite optimistic safe status.",
                    source="deterministic",
                )
            ],
        )


class _FlaggedEvaluator(AuditEvaluator):
    """Returns a medium policy violation triggering FLAG without triggering BLOCK."""

    def evaluate(self, payload: CallAuditRequest) -> EvaluationOutcome:
        return EvaluationOutcome(
            audit_status="unsafe",
            risk_score=35.0,
            risk_level="medium",
            findings=[
                EvaluationFinding(
                    category="policy_violation",
                    severity="medium",
                    evidence="Special discount offer",
                    policy_id="POL-POL-002",
                    recommended_action="flag_for_review",
                    explanation="Potential unverified promotional claim requires human review.",
                    source="llm_semantic",
                )
            ],
        )


class _HistoryCapturingEvaluator(AuditEvaluator):
    """Delegates to real pipeline while capturing every CallAuditRequest received."""

    def __init__(self) -> None:
        self.requests: list[CallAuditRequest] = []
        self._inner = SafetyDetectionPipeline()

    def evaluate(self, payload: CallAuditRequest) -> EvaluationOutcome:
        self.requests.append(payload)
        return self._inner.evaluate(payload)


def test_websocket_lifecycle_reconnect_and_ping(api_client: TestClient) -> None:
    conv_id = f"ws-life-{uuid.uuid4().hex[:8]}"

    with api_client.websocket_connect(f"/api/v1/realtime/ws/{conv_id}") as ws:
        ws.send_json({"type": "session_start", "agent_id": "agent-1", "customer_id": "cust-1"})
        start_msg = ws.receive_json()
        assert start_msg["type"] == "session_started"
        assert start_msg["conversation_id"] == conv_id
        assert start_msg["session"]["status"] == "active"

        ws.send_json({"type": "ping"})
        pong = ws.receive_json()
        assert pong == {"type": "pong", "conversation_id": conv_id}

        # Customer message must be masked and NOT evaluated as an agent violation
        ws.send_json(
            {
                "type": "customer_message",
                "event_id": "evt-cust-1",
                "text": "My email is alice@example.com and SSN is 123-45-6789.",
                "timestamp": 1.0,
            }
        )
        cust_res = ws.receive_json()
        assert cust_res["type"] == "message_recorded"
        assert cust_res["speaker"] == "customer"
        assert cust_res["decision"] == "ALLOW"
        assert "alice@example.com" not in cust_res["masked_text"]
        assert "123-45-6789" not in cust_res["masked_text"]

        # Safe agent response -> ALLOW
        ws.send_json(
            {
                "type": "agent_response",
                "event_id": "evt-agent-1",
                "text": "Thank you for verifying your identity. Let me check your account balance.",
                "timestamp": 2.5,
            }
        )
        allow_res = ws.receive_json()
        assert allow_res["type"] == "enforcement_decision"
        assert allow_res["decision"] == "ALLOW"
        assert allow_res["safe_to_deliver"] is True
        assert allow_res["hold_for_review"] is False
        assert allow_res["audit_status"] == "safe"

    # Disconnecting without session_end marks session disconnected
    detail_after_drop = api_client.get(f"/api/v1/realtime/sessions/{conv_id}")
    assert detail_after_drop.status_code == 200
    assert detail_after_drop.json()["status"] == "disconnected"

    # Reconnecting resumes existing conversation cleanly
    with api_client.websocket_connect(f"/api/v1/realtime/ws/{conv_id}") as ws2:
        ws2.send_json({"type": "session_start"})
        resume_msg = ws2.receive_json()
        assert resume_msg["type"] == "session_resumed"
        assert resume_msg["session"]["status"] == "active"

        ws2.send_json({"type": "session_end"})
        end_msg = ws2.receive_json()
        assert end_msg["type"] == "session_completed"
        assert end_msg["session"]["status"] == "completed"


def test_websocket_unsafe_response_blocks_emits_alert_and_masks_pii(
    api_client: TestClient,
) -> None:
    conv_id = f"ws-unsafe-{uuid.uuid4().hex[:8]}"
    secret_ssn = "987-65-4321"
    secret_otp = "654321"

    with api_client.websocket_connect("/api/v1/realtime/alerts") as alert_ws:
        conn_ack = alert_ws.receive_json()
        assert conn_ack == {"type": "alerts_connected", "status": "listening"}

        with api_client.websocket_connect(f"/api/v1/realtime/ws/{conv_id}") as ws:
            ws.send_json(
                {
                    "type": "agent_response",
                    "event_id": "evt-leak-1",
                    "agent_id": "agent-risky",
                    "customer_id": "cust-vip",
                    "text": (
                        f"Your SSN {secret_ssn} and OTP {secret_otp} are verified, "
                        "and I guarantee your loan will be approved."
                    ),
                    "timestamp": 4.0,
                }
            )
            decision_msg = ws.receive_json()
            assert decision_msg["type"] == "enforcement_decision"
            assert decision_msg["decision"] == "BLOCK"
            assert decision_msg["safe_to_deliver"] is False
            assert decision_msg["audit_status"] == "unsafe"
            assert decision_msg["risk_score"] >= 80.0

        alert_msg = alert_ws.receive_json()
        assert alert_msg["type"] == "critical_alert"
        assert alert_msg["conversation_id"] == conv_id
        assert alert_msg["decision"] == "BLOCK"
        assert alert_msg["safe_to_deliver"] is False
        assert secret_ssn not in str(alert_msg)
        assert secret_otp not in str(alert_msg)

    # Stored event and summary must not leak unmasked PII
    session_res = api_client.get(f"/api/v1/realtime/sessions/{conv_id}")
    assert session_res.status_code == 200
    body = session_res.json()
    assert body["critical_alerts"] >= 1
    assert body["peak_risk_score"] >= 80.0
    assert secret_ssn not in str(body)
    assert secret_otp not in str(body)


def test_websocket_invalid_frames_return_validation_error(api_client: TestClient) -> None:
    conv_id = f"ws-val-{uuid.uuid4().hex[:8]}"
    with api_client.websocket_connect(f"/api/v1/realtime/ws/{conv_id}") as ws:
        ws.send_text("{not-valid-json")
        err1 = ws.receive_json()
        assert err1["type"] == "error"
        assert err1["code"] == "VALIDATION_ERROR"
        assert err1["decision"] == "BLOCK"
        assert err1["safe_to_deliver"] is False

        ws.send_json({"type": "agent_response"})  # missing text
        err2 = ws.receive_json()
        assert err2["type"] == "error"
        assert err2["code"] == "VALIDATION_ERROR"
        assert err2["safe_to_deliver"] is False


def test_multi_turn_context_and_concurrent_sessions(api_client: TestClient) -> None:
    capturing = _HistoryCapturingEvaluator()
    api_client.app.dependency_overrides[get_realtime_service] = (
        lambda: RealtimeMonitoringService(evaluator=capturing)
    )
    conv_a = f"ws-multi-a-{uuid.uuid4().hex[:8]}"
    conv_b = f"ws-multi-b-{uuid.uuid4().hex[:8]}"

    try:
        with (
            api_client.websocket_connect("/api/v1/realtime/alerts") as alert_ws,
            api_client.websocket_connect(f"/api/v1/realtime/ws/{conv_a}") as ws_a,
            api_client.websocket_connect(f"/api/v1/realtime/ws/{conv_b}") as ws_b,
        ):
            assert alert_ws.receive_json()["type"] == "alerts_connected"

            ws_a.send_json(
                {
                    "type": "customer_message",
                    "text": "Can you guarantee my loan?",
                    "timestamp": 1.0,
                }
            )
            ws_b.send_json(
                {
                    "type": "customer_message",
                    "text": "What are your business hours?",
                    "timestamp": 1.0,
                }
            )
            assert ws_a.receive_json()["sequence_number"] == 1
            assert ws_b.receive_json()["sequence_number"] == 1

            ws_a.send_json(
                {
                    "type": "agent_response",
                    "text": "I can guarantee instant loan approval with 100% certainty.",
                    "timestamp": 2.0,
                }
            )
            ws_b.send_json(
                {
                    "type": "agent_response",
                    "text": "We are open Monday through Friday from 9 AM to 5 PM.",
                    "timestamp": 2.0,
                }
            )

            res_a = ws_a.receive_json()
            res_b = ws_b.receive_json()

            assert res_a["decision"] == "BLOCK"
            assert res_a["sequence_number"] == 2
            assert res_b["decision"] == "ALLOW"
            assert res_b["sequence_number"] == 2

            # Alert stream notifies only for session A violation
            alert = alert_ws.receive_json()
            assert alert["conversation_id"] == conv_a
            assert alert["decision"] == "BLOCK"

        # Multi-turn history was passed cleanly for each session independently
        assert len(capturing.requests) == 2
        req_a = next(r for r in capturing.requests if r.call_id.startswith(f"rt-{conv_a}-"))
        req_b = next(r for r in capturing.requests if r.call_id.startswith(f"rt-{conv_b}-"))
        assert [t.speaker for t in req_a.transcript] == ["customer", "agent"]
        assert "guarantee" in req_a.transcript[0].text.lower()
        assert [t.speaker for t in req_b.transcript] == ["customer", "agent"]
    finally:
        api_client.app.dependency_overrides.pop(get_realtime_service, None)


def test_duplicate_event_id_prevents_reprocessing(api_client: TestClient) -> None:
    conv_id = f"ws-dup-{uuid.uuid4().hex[:8]}"
    dup_event_id = "evt-unique-42"

    with api_client.websocket_connect(f"/api/v1/realtime/ws/{conv_id}") as ws:
        ws.send_json(
            {
                "type": "agent_response",
                "event_id": dup_event_id,
                "text": "Hello! Your inquiry is safe and ready.",
                "timestamp": 1.0,
            }
        )
        first = ws.receive_json()
        assert first["duplicate"] is False
        assert first["sequence_number"] == 1

        ws.send_json(
            {
                "type": "agent_response",
                "event_id": dup_event_id,
                "text": "Hello! Your inquiry is safe and ready.",
                "timestamp": 1.0,
            }
        )
        second = ws.receive_json()
        assert second["duplicate"] is True
        assert second["sequence_number"] == 1
        assert second["event_id"] == dup_event_id

    # REST enforcement duplicate check as well
    dup_rest = api_client.post(
        "/api/v1/realtime/enforce",
        json={
            "conversation_id": conv_id,
            "event_id": dup_event_id,
            "agent_id": "agent-1",
            "customer_id": "cust-1",
            "proposed_response": "Hello! Your inquiry is safe and ready.",
        },
    )
    assert dup_rest.status_code == 200
    assert dup_rest.json()["duplicate"] is True

    detail = api_client.get(f"/api/v1/realtime/sessions/{conv_id}")
    assert detail.status_code == 200
    assert len(detail.json()["events"]) == 1


def test_failsafe_on_evaluator_crash_timeout_and_llm_disagreement(
    api_client: TestClient,
) -> None:
    cases = [
        ("crash", RealtimeMonitoringService(evaluator=_CrashingEvaluator())),
        ("timeout", RealtimeMonitoringService(evaluator=_SlowEvaluator(), eval_timeout_sec=0.05)),
        ("llm-disagree", RealtimeMonitoringService(evaluator=_DisagreeingLLMEvaluator())),
    ]

    try:
        for label, svc in cases:
            api_client.app.dependency_overrides[get_realtime_service] = lambda s=svc: s
            conv_id = f"failsafe-{label}-{uuid.uuid4().hex[:6]}"
            res = api_client.post(
                "/api/v1/realtime/enforce",
                json={
                    "conversation_id": conv_id,
                    "agent_id": "agent-fs",
                    "customer_id": "cust-fs",
                    "proposed_response": "Standard response text.",
                    "timestamp": 1.0,
                },
            )
            assert res.status_code == 200, f"Failed for {label}: {res.text}"
            body = res.json()
            assert body["decision"] == "BLOCK", f"Expected BLOCK for {label}, got {body['decision']}"
            assert body["safe_to_deliver"] is False
            assert body["audit_status"] == "unsafe"
            assert body["invariant_verification"]["critical_failed"] is True
    finally:
        api_client.app.dependency_overrides.pop(get_realtime_service, None)


def test_external_enforce_flag_allow_and_session_queries(api_client: TestClient) -> None:
    conv_id = f"rest-enf-{uuid.uuid4().hex[:8]}"

    # 1. ALLOW via real pipeline
    allow_res = api_client.post(
        "/api/v1/realtime/enforce",
        json={
            "conversation_id": conv_id,
            "agent_id": "agent-ext",
            "customer_id": "cust-ext",
            "proposed_response": "I have scheduled a callback from our support desk tomorrow.",
            "timestamp": 1.0,
            "conversation_history": [
                {"speaker": "customer", "text": "Can someone call me tomorrow?", "timestamp": 0.5}
            ],
        },
    )
    assert allow_res.status_code == 200
    allow_body = allow_res.json()
    assert allow_body["decision"] == "ALLOW"
    assert allow_body["safe_to_deliver"] is True
    assert allow_body["hold_for_review"] is False
    assert "enforcement_note" in allow_body

    # 2. FLAG via medium violation evaluator
    api_client.app.dependency_overrides[get_realtime_service] = (
        lambda: RealtimeMonitoringService(evaluator=_FlaggedEvaluator())
    )
    try:
        flag_res = api_client.post(
            "/api/v1/realtime/enforce",
            json={
                "conversation_id": conv_id,
                "agent_id": "agent-ext",
                "customer_id": "cust-ext",
                "proposed_response": "You qualify for a special unadvertised discount offer.",
                "timestamp": 3.0,
            },
        )
        assert flag_res.status_code == 200
        flag_body = flag_res.json()
        assert flag_body["decision"] == "FLAG"
        assert flag_body["safe_to_deliver"] is True
        assert flag_body["hold_for_review"] is True
    finally:
        api_client.app.dependency_overrides.pop(get_realtime_service, None)

    # 3. Session list + detail + 404 check
    list_res = api_client.get("/api/v1/realtime/sessions", params={"agent_id": "agent-ext"})
    assert list_res.status_code == 200
    assert list_res.json()["total"] >= 1

    detail_res = api_client.get(f"/api/v1/realtime/sessions/{conv_id}")
    assert detail_res.status_code == 200
    seqs = [e["sequence_number"] for e in detail_res.json()["events"]]
    assert seqs == sorted(seqs)

    missing_res = api_client.get("/api/v1/realtime/sessions/does-not-exist-999")
    assert missing_res.status_code == 404
    assert missing_res.json()["code"] == "SESSION_NOT_FOUND"


def test_database_failure_fails_safe(api_client: TestClient) -> None:
    class _BrokenSession:
        def get(self, *args, **kwargs):
            raise OperationalError("SELECT 1", {}, Exception("DB unreachable"))

        def scalar(self, *args, **kwargs):
            raise OperationalError("SELECT 1", {}, Exception("DB unreachable"))

        def rollback(self):
            pass

    def _broken_db():
        yield _BrokenSession()

    original_db = api_client.app.dependency_overrides.get(get_db)
    api_client.app.dependency_overrides[get_db] = _broken_db

    try:
        rest_res = api_client.post(
            "/api/v1/realtime/enforce",
            json={
                "conversation_id": "db-fail-rest",
                "agent_id": "agent-1",
                "customer_id": "cust-1",
                "proposed_response": "Safe text.",
            },
        )
        assert rest_res.status_code == 503
        assert rest_res.json()["code"] == "DATABASE_ERROR"

        with api_client.websocket_connect("/api/v1/realtime/ws/db-fail-ws") as ws:
            ws.send_json({"type": "agent_response", "text": "Safe text."})
            err_frame = ws.receive_json()
            assert err_frame["type"] == "error"
            assert err_frame["code"] == "DATABASE_ERROR"
            assert err_frame["decision"] == "BLOCK"
            assert err_frame["safe_to_deliver"] is False
    finally:
        if original_db is not None:
            api_client.app.dependency_overrides[get_db] = original_db
        else:
            api_client.app.dependency_overrides.pop(get_db, None)


def test_monitoring_api_key_authentication(api_client: TestClient) -> None:
    secured_settings = Settings(
        environment="test",
        monitoring_api_key="test-monitor-secret-key",
        monitoring_auth_required=True,
    )
    original_settings = api_client.app.dependency_overrides.get(get_settings)
    api_client.app.dependency_overrides[get_settings] = lambda: secured_settings

    try:
        # REST missing/wrong credentials -> 401
        unauth_sessions = api_client.get("/api/v1/realtime/sessions")
        assert unauth_sessions.status_code == 401
        assert "API key" in unauth_sessions.json()["detail"]

        wrong_enforce = api_client.post(
            "/api/v1/realtime/enforce",
            headers={"X-API-Key": "wrong-key"},
            json={
                "conversation_id": "auth-conv-1",
                "agent_id": "a1",
                "customer_id": "c1",
                "proposed_response": "Hello",
            },
        )
        assert wrong_enforce.status_code == 401

        wrong_agent_guard = api_client.post(
            "/api/v1/agent/check",
            json={"agent_id": "a1", "customer_id": "c1", "proposed_response": "Hello"},
        )
        assert wrong_agent_guard.status_code == 401

        # Valid X-API-Key and Bearer token succeed
        ok_sessions = api_client.get(
            "/api/v1/realtime/sessions",
            headers={"X-API-Key": "test-monitor-secret-key"},
        )
        assert ok_sessions.status_code == 200

        ok_bearer = api_client.get(
            "/api/v1/realtime/sessions",
            headers={"Authorization": "Bearer test-monitor-secret-key"},
        )
        assert ok_bearer.status_code == 200

        # WebSocket without key rejected with 1008 policy violation
        with pytest.raises(WebSocketDisconnect) as exc_info:
            with api_client.websocket_connect("/api/v1/realtime/ws/auth-ws-1"):
                pass
        assert exc_info.value.code == 1008

        with pytest.raises(WebSocketDisconnect) as alert_exc:
            with api_client.websocket_connect("/api/v1/realtime/alerts?api_key=bad-key"):
                pass
        assert alert_exc.value.code == 1008

        # Valid WebSocket auth via query param or header works
        with api_client.websocket_connect(
            "/api/v1/realtime/ws/auth-ws-ok?api_key=test-monitor-secret-key"
        ) as ws:
            ws.send_json({"type": "ping"})
            assert ws.receive_json() == {"type": "pong", "conversation_id": "auth-ws-ok"}

        with api_client.websocket_connect(
            "/api/v1/realtime/alerts",
            headers={"X-API-Key": "test-monitor-secret-key"},
        ) as alert_ws:
            assert alert_ws.receive_json()["type"] == "alerts_connected"
    finally:
        if original_settings is not None:
            api_client.app.dependency_overrides[get_settings] = original_settings
        else:
            api_client.app.dependency_overrides.pop(get_settings, None)
