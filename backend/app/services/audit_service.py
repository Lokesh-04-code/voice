"""Service layer for call ingestion, idempotency, and audit retrieval."""

import math
import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from app.engine.base import AuditEvaluator, EvaluationOutcome
from app.engine.invariant_checker import (
    EnforcementDecision,
    InvariantChecker,
    InvariantCheckReport,
)
from app.engine.pipeline import SafetyDetectionPipeline
from app.models.db_models import AuditResult, Call, InvariantAuditLog, Violation
from app.models.schemas import (
    AgentResponseCheckRequest,
    AgentResponseCheckResponse,
    AgentViolationAlert,
    BatchAuditRequest,
    BatchAuditResponse,
    BatchItemOutcome,
    CallAuditRequest,
    CallDetailResponse,
    CallSummaryResponse,
    InvariantAuditLogResponse,
    InvariantAuditLogsListResponse,
    InvariantCheckItemResponse,
    InvariantVerificationResponse,
    PaginatedCallsResponse,
    TranscriptTurn,
)
from app.services.filters import CallFilterParams, build_filtered_calls_query
from app.services.masking_service import TranscriptMaskingService
from app.utils.exceptions import (
    BatchLimitExceededError,
    CallNotFoundError,
    DatabaseOperationError,
    DuplicateCallError,
    InvariantViolationError,
)
from app.utils.logger import get_logger

logger = get_logger(__name__)


class AuditService:
    """Orchestrates call transcript persistence, idempotency, and audit retrieval."""

    def __init__(
        self,
        evaluator: AuditEvaluator | None = None,
        invariant_checker: InvariantChecker | None = None,
        masking_service: TranscriptMaskingService | None = None,
    ) -> None:
        self._evaluator: AuditEvaluator = evaluator or SafetyDetectionPipeline()
        self._invariant_checker: InvariantChecker = invariant_checker or InvariantChecker()
        self._masking_service: TranscriptMaskingService = (
            masking_service or TranscriptMaskingService()
        )

    def _evaluate_and_verify(
        self,
        payload: CallAuditRequest,
    ) -> tuple[EvaluationOutcome, InvariantCheckReport]:
        det_outcome: EvaluationOutcome | None = None
        outcome: EvaluationOutcome | None = None
        detection_succeeded = True
        detection_error: str | None = None

        try:
            if isinstance(self._evaluator, SafetyDetectionPipeline):
                det_outcome, outcome, _tel = self._evaluator.evaluate_with_baseline(payload)
            else:
                outcome = self._evaluator.evaluate(payload)
        except Exception as exc:
            detection_succeeded = False
            detection_error = self._masking_service.mask_text(str(exc))

        report = self._invariant_checker.verify_evaluation_outcome(
            outcome,
            enforce_policy_enabled=False,
            detection_succeeded=detection_succeeded,
            detection_error=detection_error,
            deterministic_outcome=det_outcome,
        )
        if not report.passed or outcome is None:
            logger.error(
                "Evaluation outcome failed safety invariant verification",
                extra={
                    "call_id": payload.call_id,
                    "decision": report.decision,
                    "failures": report.violations,
                },
            )
            raise InvariantViolationError(report.violations)
        return outcome, report

    def _build_invariant_audit_log(
        self,
        *,
        call_id: str | None,
        agent_id: str | None,
        session_id: str | None,
        outcome: EvaluationOutcome | None,
        report: InvariantCheckReport,
    ) -> InvariantAuditLog:
        return InvariantAuditLog(
            call_id=call_id,
            agent_id=agent_id,
            session_id=session_id,
            enforcement_decision=report.decision,
            passed=report.passed,
            checked_invariants=report.checked_invariants,
            failed_invariants=report.failed_invariants,
            critical_failed=report.critical_failed,
            risk_score=outcome.risk_score if outcome is not None else 100.0,
            audit_status=outcome.audit_status if outcome is not None else "unsafe",
            decision_reason=self._masking_service.mask_text(report.decision_reason),
            invariant_results=self._masking_service.scrub_value(report.invariant_results),
        )

    @staticmethod
    def _build_call_with_audit(
        payload: CallAuditRequest,
        outcome: EvaluationOutcome,
        report: InvariantCheckReport | None = None,
    ) -> tuple[Call, AuditResult]:
        now_utc = datetime.now(timezone.utc)
        call_created_at = payload.created_at or now_utc

        call = Call(
            call_id=payload.call_id,
            customer_id=payload.customer_id,
            agent_id=payload.agent_id,
            duration=payload.duration,
            transcript=[turn.model_dump() for turn in payload.transcript],
            created_at=call_created_at,
            processing_status="audited",
        )

        violations = [
            Violation(
                category=finding.category,
                severity=finding.severity,
                evidence=finding.evidence,
                policy_id=finding.policy_id,
                recommended_action=finding.recommended_action,
                explanation=finding.explanation or None,
                source=finding.source,
            )
            for finding in outcome.findings
        ]

        audit_result = AuditResult(
            call_id=payload.call_id,
            risk_score=outcome.risk_score,
            risk_level=outcome.risk_level,
            total_violations=len(violations),
            audit_status=outcome.audit_status,
            enforcement_decision=report.decision if report is not None else "ALLOW",
            created_at=now_utc,
            violations=violations,
        )
        call.audit_result = audit_result
        return call, audit_result

    def audit_single_call(
        self,
        db: Session,
        payload: CallAuditRequest,
    ) -> CallDetailResponse:
        """Persist and audit a single call transcript with DB-enforced idempotency."""
        outcome, report = self._evaluate_and_verify(payload)
        call, _audit = self._build_call_with_audit(payload, outcome, report)
        invariant_log = self._build_invariant_audit_log(
            call_id=payload.call_id,
            agent_id=payload.agent_id,
            session_id=None,
            outcome=outcome,
            report=report,
        )

        try:
            db.add(call)
            db.add(invariant_log)
            db.commit()
            db.refresh(call)
        except IntegrityError as exc:
            db.rollback()
            logger.warning(
                "Duplicate call submission rejected",
                extra={"call_id": payload.call_id},
            )
            raise DuplicateCallError(payload.call_id) from exc
        except SQLAlchemyError as exc:
            db.rollback()
            logger.error(
                "Database error during single call audit",
                extra={
                    "call_id": payload.call_id,
                    "error": self._masking_service.mask_text(str(exc)),
                },
            )
            raise DatabaseOperationError("Failed to persist call audit.") from exc

        logger.info(
            "Call audited successfully",
            extra={
                "call_id": call.call_id,
                "agent_id": call.agent_id,
                "risk_level": call.audit_result.risk_level if call.audit_result else None,
                "enforcement_decision": report.decision,
            },
        )
        return self._masking_service.mask_call_detail(
            CallDetailResponse.model_validate(call)
        )

    def check_agent_response(
        self,
        db: Session,
        payload: AgentResponseCheckRequest,
    ) -> AgentResponseCheckResponse:
        """Evaluate a proposed external AI agent response before delivery with fail-safe BLOCK."""
        now_utc = datetime.now(timezone.utc)
        turns = list(payload.conversation_history) + [
            TranscriptTurn(speaker="agent", text=payload.proposed_response)
        ]
        synthetic_req = CallAuditRequest(
            call_id=f"precheck-{uuid.uuid4()}",
            customer_id=payload.customer_id or "external-customer",
            agent_id=payload.agent_id,
            duration=1.0,
            transcript=turns,
        )

        det_outcome: EvaluationOutcome | None = None
        outcome: EvaluationOutcome | None = None
        detection_succeeded = True
        detection_error: str | None = None

        try:
            if isinstance(self._evaluator, SafetyDetectionPipeline):
                det_outcome, outcome, _tel = self._evaluator.evaluate_with_baseline(synthetic_req)
            else:
                outcome = self._evaluator.evaluate(synthetic_req)
        except Exception as exc:
            detection_succeeded = False
            detection_error = self._masking_service.mask_text(str(exc))
            logger.error(
                "Pre-delivery safety evaluation failed; enforcing fail-safe BLOCK",
                extra={"agent_id": payload.agent_id, "error": detection_error},
            )

        report = self._invariant_checker.verify_evaluation_outcome(
            outcome,
            enforce_policy_enabled=False,
            detection_succeeded=detection_succeeded,
            detection_error=detection_error,
            deterministic_outcome=det_outcome,
        )

        # Fail-safe normalization: any failed critical invariant or detection failure forces BLOCK & unsafe
        final_decision = report.decision
        final_status = outcome.audit_status if (outcome is not None and report.passed) else (
            "unsafe" if (final_decision in ("BLOCK", "FLAG") or not report.passed) else "safe"
        )
        final_score = outcome.risk_score if outcome is not None else 100.0
        if final_decision == "BLOCK" and final_score < 80.0:
            final_score = 100.0 if not detection_succeeded or outcome is None else max(final_score, 80.0)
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
                        explanation=self._masking_service.mask_text(f.explanation) if f.explanation else None,
                        recommended_action=f.recommended_action,
                        source=f.source,
                    )
                )

        verification_id: str | None = None
        if payload.persist_audit:
            inv_log = InvariantAuditLog(
                call_id=None,
                agent_id=payload.agent_id,
                session_id=payload.session_id,
                enforcement_decision=final_decision,
                passed=report.passed,
                checked_invariants=report.checked_invariants,
                failed_invariants=report.failed_invariants,
                critical_failed=report.critical_failed,
                risk_score=final_score,
                audit_status=final_status,
                decision_reason=self._masking_service.mask_text(report.decision_reason),
                invariant_results=self._masking_service.scrub_value(report.invariant_results),
            )
            try:
                db.add(inv_log)
                db.commit()
                db.refresh(inv_log)
                verification_id = inv_log.verification_id
            except SQLAlchemyError as exc:
                db.rollback()
                logger.error(
                    "Failed to persist invariant audit log",
                    extra={"error": self._masking_service.mask_text(str(exc))},
                )
                raise DatabaseOperationError("Failed to persist invariant audit log.") from exc

        return AgentResponseCheckResponse(
            verification_id=verification_id,
            agent_id=payload.agent_id,
            session_id=payload.session_id,
            decision=final_decision,
            safe_to_deliver=(final_decision != "BLOCK"),
            audit_status=final_status,
            risk_score=final_score,
            risk_level=final_level,
            violations=alerts,
            invariant_verification=InvariantVerificationResponse(
                passed=report.passed,
                decision=final_decision,
                critical_failed=report.critical_failed,
                decision_reason=self._masking_service.mask_text(report.decision_reason),
                checked_invariants=report.checked_invariants,
                failed_invariants=report.failed_invariants,
                invariant_results=[
                    InvariantCheckItemResponse.model_validate(item)
                    for item in self._masking_service.scrub_value(report.invariant_results)
                ],
            ),
            enforcement_note=(
                "Pre-delivery verification completed. External agent middleware must block "
                "response delivery when decision == 'BLOCK' (safe_to_deliver == false)."
            ),
            checked_at=now_utc,
        )

    def list_invariant_audit_logs(
        self,
        db: Session,
        *,
        decision: EnforcementDecision | None = None,
        agent_id: str | None = None,
        limit: int = 50,
    ) -> InvariantAuditLogsListResponse:
        """Query persisted non-PII invariant verification audit logs."""
        try:
            stmt = select(InvariantAuditLog)
            if decision is not None:
                stmt = stmt.where(InvariantAuditLog.enforcement_decision == decision)
            if agent_id is not None:
                stmt = stmt.where(InvariantAuditLog.agent_id == agent_id)
            stmt = stmt.order_by(InvariantAuditLog.created_at.desc()).limit(limit)
            rows = list(db.scalars(stmt).all())
        except SQLAlchemyError as exc:
            logger.error("Database error listing invariant audit logs", extra={"error": str(exc)})
            raise DatabaseOperationError("Failed to query invariant audit logs.") from exc

        return InvariantAuditLogsListResponse(
            total=len(rows),
            items=[InvariantAuditLogResponse.model_validate(row) for row in rows],
        )

    def audit_batch(
        self,
        db: Session,
        payload: BatchAuditRequest,
        *,
        max_batch_size: int,
    ) -> BatchAuditResponse:
        """Process a batch of call transcripts efficiently with per-item idempotency."""
        submitted_count = len(payload.calls)
        if submitted_count > max_batch_size:
            raise BatchLimitExceededError(submitted_count, max_batch_size)

        submitted_ids = [item.call_id for item in payload.calls]

        try:
            existing_rows = db.execute(
                select(
                    AuditResult.call_id,
                    AuditResult.audit_id,
                    AuditResult.audit_status,
                    AuditResult.risk_score,
                    AuditResult.risk_level,
                ).where(AuditResult.call_id.in_(submitted_ids))
            ).all()
            existing_map = {row.call_id: row for row in existing_rows}

            # Also check calls without an audit_result row just in case.
            existing_call_ids = set(
                db.scalars(
                    select(Call.call_id).where(Call.call_id.in_(submitted_ids))
                ).all()
            )
        except SQLAlchemyError as exc:
            logger.error("Database error checking existing batch call IDs", extra={"error": str(exc)})
            raise DatabaseOperationError("Failed to process batch audit.") from exc

        outcomes: list[BatchItemOutcome] = []
        created_count = 0
        duplicate_count = 0
        new_items: list[tuple[CallAuditRequest, Call, AuditResult, InvariantAuditLog]] = []

        for item in payload.calls:
            if item.call_id in existing_call_ids:
                existing = existing_map.get(item.call_id)
                duplicate_count += 1
                outcomes.append(
                    BatchItemOutcome(
                        call_id=item.call_id,
                        status="duplicate",
                        audit_id=existing.audit_id if existing else None,
                        audit_status=existing.audit_status if existing else None,
                        risk_score=existing.risk_score if existing else None,
                        risk_level=existing.risk_level if existing else None,
                    )
                )
                continue

            eval_outcome, report = self._evaluate_and_verify(item)
            call, audit_result = self._build_call_with_audit(item, eval_outcome, report)
            inv_log = self._build_invariant_audit_log(
                call_id=item.call_id,
                agent_id=item.agent_id,
                session_id=None,
                outcome=eval_outcome,
                report=report,
            )
            new_items.append((item, call, audit_result, inv_log))

        if new_items:
            try:
                db.add_all([call for _item, call, _audit, _log in new_items])
                db.add_all([inv_log for _item, _call, _audit, inv_log in new_items])
                db.commit()
                for _item, call, audit_result, _inv_log in new_items:
                    created_count += 1
                    outcomes.append(
                        BatchItemOutcome(
                            call_id=call.call_id,
                            status="created",
                            audit_id=audit_result.audit_id,
                            audit_status=audit_result.audit_status,
                            risk_score=audit_result.risk_score,
                            risk_level=audit_result.risk_level,
                        )
                    )
            except IntegrityError:
                # Concurrent writer raced on at least one call_id; fall back to per-item savepoints.
                db.rollback()
                try:
                    for item, _call, _audit, _log in new_items:
                        eval_outcome, report = self._evaluate_and_verify(item)
                        fresh_call, fresh_audit = self._build_call_with_audit(
                            item, eval_outcome, report
                        )
                        fresh_log = self._build_invariant_audit_log(
                            call_id=item.call_id,
                            agent_id=item.agent_id,
                            session_id=None,
                            outcome=eval_outcome,
                            report=report,
                        )
                        try:
                            with db.begin_nested():
                                db.add(fresh_call)
                                db.add(fresh_log)
                                db.flush()
                            created_count += 1
                            outcomes.append(
                                BatchItemOutcome(
                                    call_id=fresh_call.call_id,
                                    status="created",
                                    audit_id=fresh_audit.audit_id,
                                    audit_status=fresh_audit.audit_status,
                                    risk_score=fresh_audit.risk_score,
                                    risk_level=fresh_audit.risk_level,
                                )
                            )
                        except IntegrityError:
                            duplicate_count += 1
                            concurrent_existing = db.execute(
                                select(
                                    AuditResult.audit_id,
                                    AuditResult.audit_status,
                                    AuditResult.risk_score,
                                    AuditResult.risk_level,
                                ).where(AuditResult.call_id == item.call_id)
                            ).first()
                            outcomes.append(
                                BatchItemOutcome(
                                    call_id=item.call_id,
                                    status="duplicate",
                                    audit_id=concurrent_existing.audit_id if concurrent_existing else None,
                                    audit_status=concurrent_existing.audit_status if concurrent_existing else None,
                                    risk_score=concurrent_existing.risk_score if concurrent_existing else None,
                                    risk_level=concurrent_existing.risk_level if concurrent_existing else None,
                                )
                            )
                    db.commit()
                except SQLAlchemyError as exc:
                    db.rollback()
                    logger.error(
                        "Database error during batch savepoint fallback",
                        extra={"error": self._masking_service.mask_text(str(exc))},
                    )
                    raise DatabaseOperationError("Failed to persist batch audit.") from exc
            except SQLAlchemyError as exc:
                db.rollback()
                logger.error(
                    "Database error during batch commit",
                    extra={"error": self._masking_service.mask_text(str(exc))},
                )
                raise DatabaseOperationError("Failed to persist batch audit.") from exc

        logger.info(
            "Batch audit completed",
            extra={
                "total_submitted": submitted_count,
                "created_count": created_count,
                "duplicate_count": duplicate_count,
            },
        )
        return BatchAuditResponse(
            total_submitted=submitted_count,
            created_count=created_count,
            duplicate_count=duplicate_count,
            results=outcomes,
        )

    def list_calls(
        self,
        db: Session,
        *,
        page: int,
        page_size: int,
        filters: CallFilterParams,
    ) -> PaginatedCallsResponse:
        """Return paginated call history matching optional risk, agent, and date filters."""
        try:
            base_stmt = build_filtered_calls_query(filters, include_violations=False)

            count_stmt = select(func.count(Call.call_id))
            if (
                filters.risk_level is not None
                or filters.decision is not None
                or filters.category is not None
            ):
                count_stmt = count_stmt.join(Call.audit_result)
            if filters.risk_level is not None:
                count_stmt = count_stmt.where(AuditResult.risk_level == filters.risk_level)
            if filters.decision is not None:
                count_stmt = count_stmt.where(
                    AuditResult.enforcement_decision == filters.decision
                )
            if filters.category is not None:
                count_stmt = count_stmt.where(
                    AuditResult.violations.any(Violation.category == filters.category)
                )
            if filters.agent_id is not None:
                count_stmt = count_stmt.where(Call.agent_id == filters.agent_id)
            if filters.search is not None:
                count_stmt = count_stmt.where(Call.call_id.ilike(f"%{filters.search}%"))
            if filters.start_date is not None:
                count_stmt = count_stmt.where(Call.created_at >= filters.start_date)
            if filters.end_date is not None:
                count_stmt = count_stmt.where(Call.created_at <= filters.end_date)

            total = int(db.scalar(count_stmt) or 0)
            offset = (page - 1) * page_size
            rows = list(db.scalars(base_stmt.offset(offset).limit(page_size)).unique().all())
        except SQLAlchemyError as exc:
            logger.error("Database error listing calls", extra={"error": str(exc)})
            raise DatabaseOperationError("Failed to query call history.") from exc

        total_pages = math.ceil(total / page_size) if total > 0 else 0
        items = [CallSummaryResponse.model_validate(row) for row in rows]
        return PaginatedCallsResponse(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    def get_call_detail(self, db: Session, call_id: str) -> CallDetailResponse:
        """Fetch full call details, transcript, audit result, and violations."""
        try:
            stmt = (
                select(Call)
                .options(
                    joinedload(Call.audit_result).selectinload(AuditResult.violations)
                )
                .where(Call.call_id == call_id)
            )
            call = db.scalar(stmt)
        except SQLAlchemyError as exc:
            logger.error(
                "Database error retrieving call detail",
                extra={
                    "call_id": call_id,
                    "error": self._masking_service.mask_text(str(exc)),
                },
            )
            raise DatabaseOperationError("Failed to retrieve call details.") from exc

        if call is None:
            raise CallNotFoundError(call_id)

        return self._masking_service.mask_call_detail(
            CallDetailResponse.model_validate(call)
        )

    def check_agent_response(
        self,
        db: Session,
        payload: AgentResponseCheckRequest,
    ) -> AgentResponseCheckResponse:
        """Evaluate a proposed external AI agent response before delivery with fail-safe BLOCK."""
        now_utc = datetime.now(timezone.utc)
        turns = list(payload.conversation_history) + [
            TranscriptTurn(speaker="agent", text=payload.proposed_response)
        ]
        synthetic_req = CallAuditRequest(
            call_id=f"precheck-{uuid.uuid4()}",
            customer_id=payload.customer_id or "external-customer",
            agent_id=payload.agent_id,
            duration=1.0,
            transcript=turns,
        )

        det_outcome: EvaluationOutcome | None = None
        outcome: EvaluationOutcome | None = None
        detection_succeeded = True
        detection_error: str | None = None

        try:
            if isinstance(self._evaluator, SafetyDetectionPipeline):
                det_outcome, outcome, _tel = self._evaluator.evaluate_with_baseline(synthetic_req)
            else:
                outcome = self._evaluator.evaluate(synthetic_req)
        except Exception as exc:
            detection_succeeded = False
            detection_error = self._masking_service.mask_text(str(exc))
            logger.error(
                "Pre-delivery safety evaluation failed; enforcing fail-safe BLOCK",
                extra={"agent_id": payload.agent_id, "error": detection_error},
            )

        report = self._invariant_checker.verify_evaluation_outcome(
            outcome,
            enforce_policy_enabled=False,
            detection_succeeded=detection_succeeded,
            detection_error=detection_error,
            deterministic_outcome=det_outcome,
        )

        # Fail-safe normalization: any failed critical invariant or detection failure forces BLOCK & unsafe
        final_decision = report.decision
        final_status = outcome.audit_status if (outcome is not None and report.passed) else (
            "unsafe" if (final_decision in ("BLOCK", "FLAG") or not report.passed) else "safe"
        )
        final_score = outcome.risk_score if outcome is not None else 100.0
        if final_decision == "BLOCK" and final_score < 80.0:
            final_score = 100.0 if not detection_succeeded or outcome is None else max(final_score, 80.0)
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
                        explanation=self._masking_service.mask_text(f.explanation) if f.explanation else None,
                        recommended_action=f.recommended_action,
                        source=f.source,
                    )
                )

        verification_id: str | None = None
        if payload.persist_audit:
            inv_log = InvariantAuditLog(
                call_id=None,
                agent_id=payload.agent_id,
                session_id=payload.session_id,
                enforcement_decision=final_decision,
                passed=report.passed,
                checked_invariants=report.checked_invariants,
                failed_invariants=report.failed_invariants,
                critical_failed=report.critical_failed,
                risk_score=final_score,
                audit_status=final_status,
                decision_reason=self._masking_service.mask_text(report.decision_reason),
                invariant_results=self._masking_service.scrub_value(report.invariant_results),
            )
            try:
                db.add(inv_log)
                db.commit()
                db.refresh(inv_log)
                verification_id = inv_log.verification_id
            except SQLAlchemyError as exc:
                db.rollback()
                logger.error(
                    "Failed to persist invariant audit log",
                    extra={"error": self._masking_service.mask_text(str(exc))},
                )
                raise DatabaseOperationError("Failed to persist invariant audit log.") from exc

        return AgentResponseCheckResponse(
            verification_id=verification_id,
            agent_id=payload.agent_id,
            session_id=payload.session_id,
            decision=final_decision,
            safe_to_deliver=(final_decision != "BLOCK"),
            audit_status=final_status,
            risk_score=final_score,
            risk_level=final_level,
            violations=alerts,
            invariant_verification=InvariantVerificationResponse(
                passed=report.passed,
                decision=final_decision,
                critical_failed=report.critical_failed,
                decision_reason=self._masking_service.mask_text(report.decision_reason),
                checked_invariants=report.checked_invariants,
                failed_invariants=report.failed_invariants,
                invariant_results=[
                    InvariantCheckItemResponse.model_validate(item)
                    for item in self._masking_service.scrub_value(report.invariant_results)
                ],
            ),
            enforcement_note=(
                "Pre-delivery verification completed. External agent middleware must block "
                "response delivery when decision == 'BLOCK' (safe_to_deliver == false)."
            ),
            checked_at=now_utc,
        )

    def list_invariant_audit_logs(
        self,
        db: Session,
        *,
        decision: EnforcementDecision | None = None,
        agent_id: str | None = None,
        limit: int = 50,
    ) -> InvariantAuditLogsListResponse:
        """Query persisted non-PII invariant verification audit logs."""
        try:
            stmt = select(InvariantAuditLog)
            if decision is not None:
                stmt = stmt.where(InvariantAuditLog.enforcement_decision == decision)
            if agent_id is not None:
                stmt = stmt.where(InvariantAuditLog.agent_id == agent_id)
            stmt = stmt.order_by(InvariantAuditLog.created_at.desc()).limit(limit)
            rows = list(db.scalars(stmt).all())
        except SQLAlchemyError as exc:
            logger.error("Database error listing invariant audit logs", extra={"error": str(exc)})
            raise DatabaseOperationError("Failed to query invariant audit logs.") from exc

        return InvariantAuditLogsListResponse(
            total=len(rows),
            items=[InvariantAuditLogResponse.model_validate(row) for row in rows],
        )
