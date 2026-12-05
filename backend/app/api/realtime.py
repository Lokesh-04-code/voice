"""Real-time WebSocket conversation monitoring, alert streaming, and enforcement REST API."""

import contextlib
import json
from collections.abc import Generator
from typing import Any

from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect, status
from fastapi.encoders import jsonable_encoder
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.api.dependencies import (
    get_realtime_service,
    get_safety_pipeline,
    verify_monitoring_api_key,
    verify_websocket_auth,
)
from app.config import Settings, get_settings
from app.database import get_db
from app.models.schemas import (
    RealtimeEnforceRequest,
    RealtimeEnforceResponse,
    RealtimeIncomingEvent,
    RealtimeSessionDetailResponse,
    RealtimeSessionsListResponse,
    RealtimeSessionStatus,
)
from app.services.masking_service import TranscriptMaskingService
from app.services.realtime_service import RealtimeMonitoringService, connection_manager
from app.utils.exceptions import VoiceGuardError
from app.utils.logger import get_logger

logger = get_logger(__name__)
_masker = TranscriptMaskingService()

router = APIRouter(prefix="/realtime", tags=["Real-Time Monitoring"])


@contextlib.contextmanager
def _scoped_ws_db(websocket: WebSocket) -> Generator[Session, None, None]:
    """Acquire a short-lived DB session per WebSocket event, honoring test overrides."""
    provider = websocket.app.dependency_overrides.get(get_db, get_db)
    gen = provider()
    db = next(gen)
    try:
        yield db
    finally:
        gen.close()


def _resolve_ws_settings(websocket: WebSocket) -> Settings:
    provider = websocket.app.dependency_overrides.get(get_settings, get_settings)
    return provider()


def _resolve_ws_service(websocket: WebSocket, settings: Settings) -> RealtimeMonitoringService:
    override = websocket.app.dependency_overrides.get(get_realtime_service)
    if override is not None:
        return override()
    return RealtimeMonitoringService(
        evaluator=get_safety_pipeline(settings),
        eval_timeout_sec=settings.realtime_eval_timeout_sec,
    )


async def _emit_alert_if_needed(enforce_res: RealtimeEnforceResponse) -> None:
    """Broadcast masked real-time alerts when enforcement decision is FLAG or BLOCK."""
    if enforce_res.decision == "ALLOW":
        return
    alert_type = "critical_alert" if enforce_res.decision == "BLOCK" else "safety_alert"
    alert_payload: dict[str, Any] = {
        "type": alert_type,
        "conversation_id": enforce_res.conversation_id,
        "event_id": enforce_res.event_id,
        "sequence_number": enforce_res.sequence_number,
        "decision": enforce_res.decision,
        "safe_to_deliver": enforce_res.safe_to_deliver,
        "risk_score": enforce_res.risk_score,
        "peak_risk_score": enforce_res.peak_risk_score,
        "risk_level": enforce_res.risk_level,
        "violations": [v.model_dump() for v in enforce_res.violations],
        "decision_reason": enforce_res.invariant_verification.decision_reason,
        "timestamp": enforce_res.checked_at.isoformat(),
    }
    await connection_manager.broadcast_alert(alert_payload)


@router.websocket("/ws/{conversation_id}")
async def realtime_conversation_ws(
    websocket: WebSocket,
    conversation_id: str,
) -> None:
    """Bi-directional WebSocket for live conversation monitoring and response enforcement."""
    settings = _resolve_ws_settings(websocket)
    if not verify_websocket_auth(websocket, settings):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Unauthorized")
        return

    if not conversation_id.strip() or len(conversation_id) > 128:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Invalid conversation_id")
        return

    await websocket.accept()
    connection_manager.connect_session(conversation_id, websocket)
    service = _resolve_ws_service(websocket, settings)
    session_lock = connection_manager.get_session_lock(conversation_id)

    try:
        while True:
            raw_msg = await websocket.receive_text()
            try:
                raw_json = json.loads(raw_msg)
                event = RealtimeIncomingEvent.model_validate(raw_json)
            except (json.JSONDecodeError, ValidationError) as exc:
                err_detail = (
                    _masker.scrub_value(jsonable_encoder(exc.errors()))
                    if isinstance(exc, ValidationError)
                    else "Malformed JSON frame."
                )
                await websocket.send_json(
                    {
                        "type": "error",
                        "code": "VALIDATION_ERROR",
                        "conversation_id": conversation_id,
                        "detail": err_detail,
                        "decision": "BLOCK",
                        "safe_to_deliver": False,
                    }
                )
                continue

            if event.type == "ping":
                await websocket.send_json(
                    {"type": "pong", "conversation_id": conversation_id}
                )
                continue

            async with session_lock:
                try:
                    with _scoped_ws_db(websocket) as db:
                        if event.type == "session_start":
                            res = service.start_session(
                                db,
                                conversation_id=conversation_id,
                                agent_id=event.agent_id or "agent-default",
                                customer_id=event.customer_id or "customer-default",
                                event_id=event.event_id,
                            )
                            await websocket.send_json(res)

                        elif event.type == "customer_message":
                            if not event.text:
                                await websocket.send_json(
                                    {
                                        "type": "error",
                                        "code": "VALIDATION_ERROR",
                                        "conversation_id": conversation_id,
                                        "detail": "customer_message requires non-empty text.",
                                    }
                                )
                                continue
                            res = service.record_customer_message(
                                db,
                                conversation_id=conversation_id,
                                text=event.text,
                                event_id=event.event_id,
                                timestamp=event.timestamp,
                                agent_id=event.agent_id or "agent-default",
                                customer_id=event.customer_id or "customer-default",
                            )
                            await websocket.send_json(res)

                        elif event.type == "agent_response":
                            if not event.text:
                                await websocket.send_json(
                                    {
                                        "type": "error",
                                        "code": "VALIDATION_ERROR",
                                        "conversation_id": conversation_id,
                                        "detail": "agent_response requires non-empty text.",
                                        "decision": "BLOCK",
                                        "safe_to_deliver": False,
                                    }
                                )
                                continue

                            enforce_req = RealtimeEnforceRequest(
                                conversation_id=conversation_id,
                                event_id=event.event_id,
                                agent_id=event.agent_id or "agent-default",
                                customer_id=event.customer_id or "customer-default",
                                proposed_response=event.text,
                                timestamp=event.timestamp,
                            )
                            enforce_res = await service.evaluate_agent_response_with_timeout(
                                db, enforce_req
                            )
                            frame = {
                                "type": "enforcement_decision",
                                **enforce_res.model_dump(mode="json"),
                            }
                            await websocket.send_json(frame)
                            if not enforce_res.duplicate:
                                await _emit_alert_if_needed(enforce_res)

                        elif event.type == "session_end":
                            res = service.end_session(
                                db,
                                conversation_id=conversation_id,
                                event_id=event.event_id,
                            )
                            await websocket.send_json(res)

                except VoiceGuardError as exc:
                    await websocket.send_json(
                        {
                            "type": "error",
                            "code": exc.error_code,
                            "conversation_id": conversation_id,
                            "detail": _masker.mask_text(exc.message),
                            "decision": "BLOCK",
                            "safe_to_deliver": False,
                        }
                    )
                except Exception as exc:
                    logger.error(
                        "Unexpected WebSocket event processing failure; fail-safe BLOCK",
                        extra={"conversation_id": conversation_id, "error": _masker.mask_text(str(exc))},
                    )
                    await websocket.send_json(
                        {
                            "type": "error",
                            "code": "INTERNAL_ERROR",
                            "conversation_id": conversation_id,
                            "detail": "Internal monitoring error; fail-safe BLOCK enforced.",
                            "decision": "BLOCK",
                            "safe_to_deliver": False,
                        }
                    )
    except WebSocketDisconnect:
        pass
    finally:
        remaining = connection_manager.disconnect_session(conversation_id, websocket)
        if remaining == 0:
            try:
                with _scoped_ws_db(websocket) as db:
                    service.mark_disconnected(db, conversation_id)
            except Exception:
                pass


@router.websocket("/alerts")
async def realtime_alerts_ws(websocket: WebSocket) -> None:
    """WebSocket stream delivering real-time safety decisions and critical violation alerts."""
    settings = _resolve_ws_settings(websocket)
    if not verify_websocket_auth(websocket, settings):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Unauthorized")
        return

    await websocket.accept()
    connection_manager.connect_alerts(websocket)
    await websocket.send_json({"type": "alerts_connected", "status": "listening"})

    try:
        while True:
            msg = await websocket.receive_text()
            if msg.strip().lower() == "ping":
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        pass
    finally:
        connection_manager.disconnect_alerts(websocket)


@router.post(
    "/enforce",
    response_model=RealtimeEnforceResponse,
    dependencies=[Depends(verify_monitoring_api_key)],
    summary="Real-time pre-delivery enforcement check bound to a conversation session",
)
async def enforce_agent_response(
    payload: RealtimeEnforceRequest,
    db: Session = Depends(get_db),
    service: RealtimeMonitoringService = Depends(get_realtime_service),
) -> RealtimeEnforceResponse:
    """Evaluate a proposed agent response within its live session and emit real-time alerts."""
    session_lock = connection_manager.get_session_lock(payload.conversation_id)
    async with session_lock:
        enforce_res = await service.evaluate_agent_response_with_timeout(db, payload)
    if not enforce_res.duplicate:
        await _emit_alert_if_needed(enforce_res)
        await connection_manager.send_to_session(
            payload.conversation_id,
            {"type": "enforcement_decision", **enforce_res.model_dump(mode="json")},
        )
    return enforce_res


@router.get(
    "/sessions",
    response_model=RealtimeSessionsListResponse,
    dependencies=[Depends(verify_monitoring_api_key)],
    summary="List real-time monitoring sessions and risk summaries",
)
def list_realtime_sessions(
    status_filter: RealtimeSessionStatus | None = Query(default=None, alias="status"),
    agent_id: str | None = Query(default=None, min_length=1, max_length=128),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    service: RealtimeMonitoringService = Depends(get_realtime_service),
) -> RealtimeSessionsListResponse:
    """Return active, disconnected, and completed real-time monitoring sessions."""
    return service.list_sessions(
        db,
        status_filter=status_filter,
        agent_id=agent_id.strip() if agent_id else None,
        limit=limit,
    )


@router.get(
    "/sessions/{conversation_id}",
    response_model=RealtimeSessionDetailResponse,
    dependencies=[Depends(verify_monitoring_api_key)],
    summary="Get real-time monitoring session details and ordered masked events",
)
def get_realtime_session(
    conversation_id: str,
    db: Session = Depends(get_db),
    service: RealtimeMonitoringService = Depends(get_realtime_service),
) -> RealtimeSessionDetailResponse:
    """Return session state, risk tracking metrics, and ordered masked conversation events."""
    return service.get_session_detail(db, conversation_id)
