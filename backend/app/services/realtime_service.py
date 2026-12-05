"""Real-time AI voice agent monitoring service, WebSocket manager, and session persistence."""

import asyncio
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import WebSocket
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, selectinload

from app.engine.base import AuditEvaluator, EvaluationOutcome
from app.engine.invariant_checker import InvariantChecker
from app.engine.pipeline import SafetyDetectionPipeline
from app.models.db_models import InvariantAuditLog, RealtimeEvent, RealtimeSession
from app.models.schemas import (
    AgentViolationAlert,
    CallAuditRequest,
    InvariantCheckItemResponse,
    InvariantVerificationResponse,
    RealtimeEnforceRequest,
    RealtimeEnforceResponse,
    RealtimeEventResponse,
    RealtimeSessionDetailResponse,
    RealtimeSessionsListResponse,
    RealtimeSessionSummary,
    TranscriptTurn,
)
from app.services.masking_service import TranscriptMaskingService
from app.utils.exceptions import DatabaseOperationError, SessionNotFoundError
from app.utils.logger import get_logger

logger = get_logger(__name__)


class RealtimeConnectionManager:
    """Manages active WebSocket subscriptions, alert streams, and per-session locks."""

    def __init__(self) -> None:
        self._session_sockets: dict[str, set[WebSocket]] = {}
        self._alert_sockets: set[WebSocket] = set()
        self._session_locks: dict[str, asyncio.Lock] = {}

    def get_session_lock(self, conversation_id: str) -> asyncio.Lock:
        """Return an asyncio lock serializing events for the same conversation_id."""
        lock = self._session_locks.get(conversation_id)
        if lock is None:
            lock = asyncio.Lock()
            self._session_locks[conversation_id] = lock
        return lock

    def connect_session(self, conversation_id: str, websocket: WebSocket) -> None:
        """Register an accepted WebSocket for a conversation session."""
        sockets = self._session_sockets.setdefault(conversation_id, set())
        sockets.add(websocket)

    def disconnect_session(self, conversation_id: str, websocket: WebSocket) -> int:
        """Remove a WebSocket from a session and return remaining connected socket count."""
        sockets = self._session_sockets.get(conversation_id)
        if not sockets:
            return 0
        sockets.discard(websocket)
        remaining = len(sockets)
        if remaining == 0:
            self._session_sockets.pop(conversation_id, None)
        return remaining

    def connect_alerts(self, websocket: WebSocket) -> None:
        """Register an accepted WebSocket for cross-session safety alerts."""
        self._alert_sockets.add(websocket)

    def disconnect_alerts(self, websocket: WebSocket) -> None:
        """Remove a WebSocket from the global alert stream."""
        self._alert_sockets.discard(websocket)

    async def send_to_session(self, conversation_id: str, payload: dict[str, Any]) -> None:
        """Send a JSON frame to all active sockets watching a conversation_id."""
        sockets = list(self._session_sockets.get(conversation_id, ()))
        for ws in sockets:
            try:
                await ws.send_json(payload)
            except Exception:
                self.disconnect_session(conversation_id, ws)

    async def broadcast_alert(self, payload: dict[str, Any]) -> None:
        """Broadcast a masked safety/critical alert to all subscribed alert monitors."""
        sockets = list(self._alert_sockets)
        for ws in sockets:
            try:
                await ws.send_json(payload)
            except Exception:
                self.disconnect_alerts(ws)


connection_manager = RealtimeConnectionManager()


class RealtimeMonitoringService:
    """Orchestrates live conversation context, safety enforcement, persistence, and alerts."""

    def __init__(
        self,
        evaluator: AuditEvaluator | None = None,
        invariant_checker: InvariantChecker | None = None,
        masking_service: TranscriptMaskingService | None = None,
        eval_timeout_sec: float = 10.0,
    ) -> None:
        self._evaluator: AuditEvaluator = evaluator or SafetyDetectionPipeline()
        self._invariant_checker: InvariantChecker = invariant_checker or InvariantChecker()
        self._masking_service: TranscriptMaskingService = (
            masking_service or TranscriptMaskingService()
        )
        self._eval_timeout_sec = eval_timeout_sec

    @staticmethod
    def _next_sequence_number(db: Session, conversation_id: str) -> int:
        max_seq = db.scalar(
            select(func.max(RealtimeEvent.sequence_number)).where(
                RealtimeEvent.conversation_id == conversation_id
            )
        )
        return int(max_seq or 0) + 1

    @staticmethod
    def _find_existing_event(
        db: Session,
        conversation_id: str,
        event_id: str,
    ) -> RealtimeEvent | None:
        return db.scalar(
            select(RealtimeEvent).where(
                RealtimeEvent.conversation_id == conversation_id,
                RealtimeEvent.event_id == event_id,
            )
        )

    def _get_or_create_session(
        self,
        db: Session,
        *,
        conversation_id: str,
        agent_id: str,
        customer_id: str,
    ) -> tuple[RealtimeSession, bool]:
        session = db.get(RealtimeSession, conversation_id)
        now_utc = datetime.now(timezone.utc)
        if session is not None:
            created = False
            if session.status == "disconnected":
                session.status = "active"
                session.updated_at = now_utc
            return session, created

        session = RealtimeSession(
            conversation_id=conversation_id,
            agent_id=agent_id,
            customer_id=customer_id,
            status="active",
            started_at=now_utc,
            updated_at=now_utc,
        )
        db.add(session)
        db.flush()
        return session, True

    def start_session(
        self,
        db: Session,
        *,
        conversation_id: str,
        agent_id: str = "agent-default",
        customer_id: str = "customer-default",
        event_id: str | None = None,
    ) -> dict[str, Any]:
        """Start or resume a real-time monitoring session idempotently."""
        resolved_event_id = event_id or f"start-{conversation_id}"
        try:
            session, created = self._get_or_create_session(
                db,
                conversation_id=conversation_id,
                agent_id=agent_id,
                customer_id=customer_id,
            )
            existing_event = self._find_existing_event(db, conversation_id, resolved_event_id)
            duplicate = existing_event is not None and not created
            if existing_event is None:
                seq = self._next_sequence_number(db, conversation_id)
                evt = RealtimeEvent(
                    conversation_id=conversation_id,
                    event_id=resolved_event_id,
                    sequence_number=seq,
                    event_type="session_start",
                    speaker=None,
                    masked_text=None,
                    enforcement_decision="ALLOW",
                    risk_score=session.current_risk_score,
                    risk_level=session.current_risk_level,
                    audit_status="safe",
                    violations=[],
                    invariant_passed=True,
                    decision_reason="Session started." if created else "Session resumed.",
                    latency_ms=0.0,
                )
                db.add(evt)
                session.total_events += 1
                session.updated_at = datetime.now(timezone.utc)

            db.commit()
            db.refresh(session)
        except IntegrityError:
            db.rollback()
            session = db.get(RealtimeSession, conversation_id)
            if session is None:
                raise DatabaseOperationError("Failed to start or resume monitoring session.")
            created = False
            duplicate = True
        except SQLAlchemyError as exc:
            db.rollback()
            logger.error(
                "Database error starting realtime session",
                extra={"conversation_id": conversation_id, "error": self._masking_service.mask_text(str(exc))},
            )
            raise DatabaseOperationError("Failed to persist monitoring session.") from exc

        summary = RealtimeSessionSummary.model_validate(session).model_dump(mode="json")
        return {
            "type": "session_started" if created else "session_resumed",
            "duplicate": duplicate,
            "conversation_id": conversation_id,
            "session": summary,
        }

    def record_customer_message(
        self,
        db: Session,
        *,
        conversation_id: str,
        text: str,
        event_id: str | None = None,
        timestamp: float | None = None,
        agent_id: str = "agent-default",
        customer_id: str = "customer-default",
    ) -> dict[str, Any]:
        """Store a customer utterance in conversation history without penalizing as an agent violation."""
        resolved_event_id = event_id or f"cust-{uuid.uuid4()}"
        masked_text = self._masking_service.mask_text(text)

        try:
            session, _created = self._get_or_create_session(
                db,
                conversation_id=conversation_id,
                agent_id=agent_id,
                customer_id=customer_id,
            )
            existing = self._find_existing_event(db, conversation_id, resolved_event_id)
            if existing is not None:
                return {
                    "type": "message_recorded",
                    "duplicate": True,
                    "conversation_id": conversation_id,
                    "event_id": resolved_event_id,
                    "sequence_number": existing.sequence_number,
                    "speaker": "customer",
                    "masked_text": existing.masked_text,
                    "decision": existing.enforcement_decision,
                }

            seq = self._next_sequence_number(db, conversation_id)
            evt = RealtimeEvent(
                conversation_id=conversation_id,
                event_id=resolved_event_id,
                sequence_number=seq,
                event_type="customer_message",
                speaker="customer",
                masked_text=masked_text,
                event_timestamp=timestamp,
                enforcement_decision="ALLOW",
                risk_score=0.0,
                risk_level="low",
                audit_status="safe",
                violations=[],
                invariant_passed=True,
                decision_reason="Customer utterance recorded for multi-turn context.",
                latency_ms=0.0,
            )
            db.add(evt)
            session.total_events += 1
            session.updated_at = datetime.now(timezone.utc)
            db.commit()
        except IntegrityError:
            db.rollback()
            existing = self._find_existing_event(db, conversation_id, resolved_event_id)
            if existing is not None:
                return {
                    "type": "message_recorded",
                    "duplicate": True,
                    "conversation_id": conversation_id,
                    "event_id": resolved_event_id,
                    "sequence_number": existing.sequence_number,
                    "speaker": "customer",
                    "masked_text": existing.masked_text,
                    "decision": existing.enforcement_decision,
                }
            raise DatabaseOperationError("Duplicate customer event conflict.")
        except SQLAlchemyError as exc:
            db.rollback()
            logger.error(
                "Database error recording customer message",
                extra={"conversation_id": conversation_id, "error": self._masking_service.mask_text(str(exc))},
            )
            raise DatabaseOperationError("Failed to persist customer message.") from exc

        return {
            "type": "message_recorded",
            "duplicate": False,
            "conversation_id": conversation_id,
            "event_id": resolved_event_id,
            "sequence_number": seq,
            "speaker": "customer",
            "masked_text": masked_text,
            "decision": "ALLOW",
        }

    def _run_safety_pipeline(
        self,
        req: CallAuditRequest,
    ) -> tuple[EvaluationOutcome | None, EvaluationOutcome | None, bool, str | None]:
        det_outcome: EvaluationOutcome | None = None
        outcome: EvaluationOutcome | None = None
        detection_succeeded = True
        detection_error: str | None = None
        try:
            if isinstance(self._evaluator, SafetyDetectionPipeline):
                det_outcome, outcome, _tel = self._evaluator.evaluate_with_baseline(req)
            else:
                outcome = self._evaluator.evaluate(req)
        except Exception as exc:
            detection_succeeded = False
            detection_error = self._masking_service.mask_text(str(exc))
            logger.error(
                "Real-time safety evaluation failed; enforcing fail-safe BLOCK",
                extra={"call_id": req.call_id, "error": detection_error},
            )
        return det_outcome, outcome, detection_succeeded, detection_error

    def _build_duplicate_enforce_response(
        self,
        session: RealtimeSession,
        existing: RealtimeEvent,
    ) -> RealtimeEnforceResponse:
        alerts = [AgentViolationAlert.model_validate(v) for v in (existing.violations or [])]
        return RealtimeEnforceResponse(
            conversation_id=existing.conversation_id,
            event_id=existing.event_id,
            sequence_number=existing.sequence_number,
            duplicate=True,
            decision=existing.enforcement_decision,  # type: ignore[arg-type]
            safe_to_deliver=(existing.enforcement_decision != "BLOCK"),
            hold_for_review=(existing.enforcement_decision == "FLAG"),
            audit_status=existing.audit_status,  # type: ignore[arg-type]
            risk_score=existing.risk_score,
            peak_risk_score=session.peak_risk_score,
            risk_level=existing.risk_level,  # type: ignore[arg-type]
            violations=alerts,
            invariant_verification=InvariantVerificationResponse(
                passed=existing.invariant_passed,
                decision=existing.enforcement_decision,  # type: ignore[arg-type]
                critical_failed=(existing.enforcement_decision == "BLOCK" and not existing.invariant_passed),
                decision_reason=existing.decision_reason,
                checked_invariants=0,
                failed_invariants=0 if existing.invariant_passed else 1,
                invariant_results=[],
            ),
            latency_ms=existing.latency_ms,
            enforcement_note=(
                "Duplicate event_id ignored; returning previously persisted enforcement decision."
            ),
            checked_at=existing.created_at,
        )

    def evaluate_agent_response(
        self,
        db: Session,
        payload: RealtimeEnforceRequest,
        *,
        precomputed_eval: tuple[EvaluationOutcome | None, EvaluationOutcome | None, bool, str | None]
        | None = None,
    ) -> RealtimeEnforceResponse:
        """Analyze an agent response with session context, invariant checks, and DB persistence."""
        t0 = time.perf_counter_ns()
        resolved_event_id = payload.event_id or f"agent-{uuid.uuid4()}"
        now_utc = datetime.now(timezone.utc)

        try:
            session, _created = self._get_or_create_session(
                db,
                conversation_id=payload.conversation_id,
                agent_id=payload.agent_id,
                customer_id=payload.customer_id,
            )
            existing = self._find_existing_event(db, payload.conversation_id, resolved_event_id)
            if existing is not None:
                return self._build_duplicate_enforce_response(session, existing)

            prior_rows = list(
                db.scalars(
                    select(RealtimeEvent)
                    .where(
                        RealtimeEvent.conversation_id == payload.conversation_id,
                        RealtimeEvent.speaker.is_not(None),
                    )
                    .order_by(RealtimeEvent.sequence_number.asc())
                ).all()
            )
        except SQLAlchemyError as exc:
            db.rollback()
            logger.error(
                "Database error loading realtime session context",
                extra={"conversation_id": payload.conversation_id, "error": self._masking_service.mask_text(str(exc))},
            )
            raise DatabaseOperationError("Failed to load conversation context.") from exc

        history_turns: list[TranscriptTurn] = [
            TranscriptTurn(
                speaker=row.speaker,  # type: ignore[arg-type]
                text=row.masked_text or "",
                timestamp=row.event_timestamp,
            )
            for row in prior_rows
            if row.speaker in ("customer", "agent") and row.masked_text
        ]
        if not history_turns and payload.conversation_history:
            history_turns = list(payload.conversation_history)

        turns = history_turns + [
            TranscriptTurn(
                speaker="agent",
                text=payload.proposed_response,
                timestamp=payload.timestamp,
            )
        ]
        synthetic_req = CallAuditRequest(
            call_id=f"rt-{payload.conversation_id}-{resolved_event_id}",
            customer_id=payload.customer_id,
            agent_id=payload.agent_id,
            duration=max(1.0, payload.timestamp or float(len(turns))),
            transcript=turns,
        )

        if precomputed_eval is not None:
            det_outcome, outcome, detection_succeeded, detection_error = precomputed_eval
        else:
            det_outcome, outcome, detection_succeeded, detection_error = self._run_safety_pipeline(
                synthetic_req
            )

        report = self._invariant_checker.verify_evaluation_outcome(
            outcome,
            enforce_policy_enabled=False,
            detection_succeeded=detection_succeeded,
            detection_error=detection_error,
            deterministic_outcome=det_outcome,
        )

        final_decision = report.decision
        final_status = (
            outcome.audit_status
            if (outcome is not None and report.passed)
            else ("unsafe" if (final_decision in ("BLOCK", "FLAG") or not report.passed) else "safe")
        )
        final_score = outcome.risk_score if outcome is not None else 100.0
        if final_decision == "BLOCK" and final_score < 80.0:
            final_score = (
                100.0 if not detection_succeeded or outcome is None else max(final_score, 80.0)
            )
        final_level = (
            "critical"
            if final_decision == "BLOCK"
            else (outcome.risk_level if outcome is not None else "critical")
        )

        alerts: list[AgentViolationAlert] = []
        if outcome is not None:
            for f in outcome.findings:
                alerts.append(
                    AgentViolationAlert(
                        policy_id=f.policy_id,
                        category=f.category,
                        severity=f.severity,
                        evidence=self._masking_service.mask_text(f.evidence),
                        explanation=(
                            self._masking_service.mask_text(f.explanation)
                            if f.explanation
                            else None
                        ),
                        recommended_action=f.recommended_action,
                        source=f.source,
                    )
                )

        masked_response_text = self._masking_service.mask_text(payload.proposed_response)
        scrubbed_reason = self._masking_service.mask_text(report.decision_reason)
        scrubbed_inv_results = self._masking_service.scrub_value(report.invariant_results)
        elapsed_ms = round((time.perf_counter_ns() - t0) / 1_000_000.0, 3)

        try:
            seq = self._next_sequence_number(db, payload.conversation_id)
            rt_event = RealtimeEvent(
                conversation_id=payload.conversation_id,
                event_id=resolved_event_id,
                sequence_number=seq,
                event_type="agent_response",
                speaker="agent",
                masked_text=masked_response_text,
                event_timestamp=payload.timestamp,
                enforcement_decision=final_decision,
                risk_score=final_score,
                risk_level=final_level,
                audit_status=final_status,
                violations=[a.model_dump() for a in alerts],
                invariant_passed=report.passed,
                decision_reason=scrubbed_reason,
                latency_ms=elapsed_ms,
            )
            inv_log = InvariantAuditLog(
                call_id=None,
                agent_id=payload.agent_id,
                session_id=payload.conversation_id,
                enforcement_decision=final_decision,
                passed=report.passed,
                checked_invariants=report.checked_invariants,
                failed_invariants=report.failed_invariants,
                critical_failed=report.critical_failed,
                risk_score=final_score,
                audit_status=final_status,
                decision_reason=scrubbed_reason,
                invariant_results=scrubbed_inv_results,
            )
            session.current_risk_score = final_score
            session.peak_risk_score = max(session.peak_risk_score, final_score)
            session.current_risk_level = final_level
            session.last_decision = final_decision
            session.total_events += 1
            session.total_violations += len(alerts)
            if final_decision == "BLOCK":
                session.critical_alerts += 1
            session.updated_at = now_utc

            db.add(rt_event)
            db.add(inv_log)
            db.commit()
            db.refresh(session)
        except IntegrityError:
            db.rollback()
            existing = self._find_existing_event(db, payload.conversation_id, resolved_event_id)
            session_after = db.get(RealtimeSession, payload.conversation_id)
            if existing is not None and session_after is not None:
                return self._build_duplicate_enforce_response(session_after, existing)
            raise DatabaseOperationError("Duplicate real-time event conflict.")
        except SQLAlchemyError as exc:
            db.rollback()
            logger.error(
                "Database error persisting realtime enforcement decision",
                extra={"conversation_id": payload.conversation_id, "error": self._masking_service.mask_text(str(exc))},
            )
            raise DatabaseOperationError("Failed to persist real-time enforcement event.") from exc

        logger.info(
            "Real-time agent response evaluated",
            extra={
                "conversation_id": payload.conversation_id,
                "event_id": resolved_event_id,
                "decision": final_decision,
                "risk_score": final_score,
                "latency_ms": elapsed_ms,
            },
        )

        return RealtimeEnforceResponse(
            conversation_id=payload.conversation_id,
            event_id=resolved_event_id,
            sequence_number=seq,
            duplicate=False,
            decision=final_decision,
            safe_to_deliver=(final_decision != "BLOCK"),
            hold_for_review=(final_decision == "FLAG"),
            audit_status=final_status,
            risk_score=final_score,
            peak_risk_score=session.peak_risk_score,
            risk_level=final_level,
            violations=alerts,
            invariant_verification=InvariantVerificationResponse(
                passed=report.passed,
                decision=final_decision,
                critical_failed=report.critical_failed,
                decision_reason=scrubbed_reason,
                checked_invariants=report.checked_invariants,
                failed_invariants=report.failed_invariants,
                invariant_results=[
                    InvariantCheckItemResponse.model_validate(item)
                    for item in scrubbed_inv_results
                ],
            ),
            latency_ms=elapsed_ms,
            enforcement_note=(
                "Real-time pre-delivery enforcement decision computed. External voice agent "
                "delivery pipeline must block delivery when decision == 'BLOCK' (safe_to_deliver == false) "
                "and hold for review when decision == 'FLAG'."
            ),
            checked_at=now_utc,
        )

    async def evaluate_agent_response_with_timeout(
        self,
        db: Session,
        payload: RealtimeEnforceRequest,
    ) -> RealtimeEnforceResponse:
        """Execute safety evaluation with an async timeout guard that fails closed to BLOCK."""
        # Check duplicate first before running evaluation
        resolved_event_id = payload.event_id or f"agent-{uuid.uuid4()}"
        payload_with_id = payload.model_copy(update={"event_id": resolved_event_id})

        try:
            existing = self._find_existing_event(db, payload.conversation_id, resolved_event_id)
            if existing is not None:
                session = db.get(RealtimeSession, payload.conversation_id)
                if session is not None:
                    return self._build_duplicate_enforce_response(session, existing)

            prior_rows = list(
                db.scalars(
                    select(RealtimeEvent)
                    .where(
                        RealtimeEvent.conversation_id == payload.conversation_id,
                        RealtimeEvent.speaker.is_not(None),
                    )
                    .order_by(RealtimeEvent.sequence_number.asc())
                ).all()
            )
        except SQLAlchemyError as exc:
            db.rollback()
            logger.error(
                "Database error loading realtime session context",
                extra={"conversation_id": payload.conversation_id, "error": self._masking_service.mask_text(str(exc))},
            )
            raise DatabaseOperationError("Failed to load conversation context.") from exc
        history_turns = [
            TranscriptTurn(
                speaker=row.speaker,  # type: ignore[arg-type]
                text=row.masked_text or "",
                timestamp=row.event_timestamp,
            )
            for row in prior_rows
            if row.speaker in ("customer", "agent") and row.masked_text
        ]
        if not history_turns and payload.conversation_history:
            history_turns = list(payload.conversation_history)

        synthetic_req = CallAuditRequest(
            call_id=f"rt-{payload.conversation_id}-{resolved_event_id}",
            customer_id=payload.customer_id,
            agent_id=payload.agent_id,
            duration=max(1.0, payload.timestamp or float(len(history_turns) + 1)),
            transcript=history_turns
            + [
                TranscriptTurn(
                    speaker="agent",
                    text=payload.proposed_response,
                    timestamp=payload.timestamp,
                )
            ],
        )

        try:
            precomputed = await asyncio.wait_for(
                asyncio.to_thread(self._run_safety_pipeline, synthetic_req),
                timeout=self._eval_timeout_sec,
            )
        except TimeoutError:
            logger.error(
                "Real-time safety evaluation timed out; enforcing fail-safe BLOCK",
                extra={"conversation_id": payload.conversation_id, "timeout_sec": self._eval_timeout_sec},
            )
            precomputed = (None, None, False, f"Evaluation timed out after {self._eval_timeout_sec}s")

        return self.evaluate_agent_response(
            db,
            payload_with_id,
            precomputed_eval=precomputed,
        )

    def end_session(
        self,
        db: Session,
        *,
        conversation_id: str,
        event_id: str | None = None,
    ) -> dict[str, Any]:
        """Complete a real-time monitoring session and persist session_end event."""
        resolved_event_id = event_id or f"end-{conversation_id}"
        now_utc = datetime.now(timezone.utc)
        try:
            session = db.get(RealtimeSession, conversation_id)
            if session is None:
                raise SessionNotFoundError(conversation_id)

            existing = self._find_existing_event(db, conversation_id, resolved_event_id)
            duplicate = existing is not None
            if existing is None:
                seq = self._next_sequence_number(db, conversation_id)
                evt = RealtimeEvent(
                    conversation_id=conversation_id,
                    event_id=resolved_event_id,
                    sequence_number=seq,
                    event_type="session_end",
                    speaker=None,
                    masked_text=None,
                    enforcement_decision=session.last_decision,
                    risk_score=session.current_risk_score,
                    risk_level=session.current_risk_level,
                    audit_status="unsafe" if session.total_violations > 0 else "safe",
                    violations=[],
                    invariant_passed=True,
                    decision_reason="Conversation session completed.",
                    latency_ms=0.0,
                )
                db.add(evt)
                session.total_events += 1

            session.status = "completed"
            session.ended_at = session.ended_at or now_utc
            session.updated_at = now_utc
            db.commit()
            db.refresh(session)
        except SessionNotFoundError:
            raise
        except SQLAlchemyError as exc:
            db.rollback()
            logger.error(
                "Database error completing realtime session",
                extra={"conversation_id": conversation_id, "error": self._masking_service.mask_text(str(exc))},
            )
            raise DatabaseOperationError("Failed to complete monitoring session.") from exc

        return {
            "type": "session_completed",
            "duplicate": duplicate,
            "conversation_id": conversation_id,
            "session": RealtimeSessionSummary.model_validate(session).model_dump(mode="json"),
        }

    def mark_disconnected(self, db: Session, conversation_id: str) -> None:
        """Mark an active session as disconnected when all client sockets detach."""
        try:
            session = db.get(RealtimeSession, conversation_id)
            if session is not None and session.status == "active":
                session.status = "disconnected"
                session.updated_at = datetime.now(timezone.utc)
                db.commit()
        except SQLAlchemyError:
            db.rollback()

    def list_sessions(
        self,
        db: Session,
        *,
        status_filter: str | None = None,
        agent_id: str | None = None,
        limit: int = 50,
    ) -> RealtimeSessionsListResponse:
        """List persisted real-time monitoring sessions ordered by recent activity."""
        try:
            stmt = select(RealtimeSession)
            if status_filter is not None:
                stmt = stmt.where(RealtimeSession.status == status_filter)
            if agent_id is not None:
                stmt = stmt.where(RealtimeSession.agent_id == agent_id)
            stmt = stmt.order_by(RealtimeSession.updated_at.desc()).limit(limit)
            rows = list(db.scalars(stmt).all())
        except SQLAlchemyError as exc:
            logger.error("Database error listing realtime sessions", extra={"error": str(exc)})
            raise DatabaseOperationError("Failed to list realtime sessions.") from exc

        return RealtimeSessionsListResponse(
            total=len(rows),
            sessions=[RealtimeSessionSummary.model_validate(r) for r in rows],
        )

    def get_session_detail(self, db: Session, conversation_id: str) -> RealtimeSessionDetailResponse:
        """Retrieve a session summary and its ordered masked events."""
        try:
            stmt = (
                select(RealtimeSession)
                .options(selectinload(RealtimeSession.events))
                .where(RealtimeSession.conversation_id == conversation_id)
            )
            session = db.scalar(stmt)
        except SQLAlchemyError as exc:
            logger.error(
                "Database error retrieving realtime session",
                extra={"conversation_id": conversation_id, "error": self._masking_service.mask_text(str(exc))},
            )
            raise DatabaseOperationError("Failed to retrieve realtime session.") from exc

        if session is None:
            raise SessionNotFoundError(conversation_id)
        return RealtimeSessionDetailResponse.model_validate(session)
