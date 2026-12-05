"""Service layer for call ingestion, idempotency, and audit retrieval."""

import math
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from app.engine.base import AuditEvaluator, EvaluationOutcome
from app.engine.invariant_checker import InvariantChecker
from app.engine.pipeline import SafetyDetectionPipeline
from app.models.db_models import AuditResult, Call, Violation
from app.models.schemas import (
    BatchAuditRequest,
    BatchAuditResponse,
    BatchItemOutcome,
    CallAuditRequest,
    CallDetailResponse,
    CallSummaryResponse,
    PaginatedCallsResponse,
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

    def _evaluate_and_verify(self, payload: CallAuditRequest) -> EvaluationOutcome:
        outcome = self._evaluator.evaluate(payload)
        report = self._invariant_checker.verify_evaluation_outcome(
            outcome,
            enforce_policy_enabled=False,
        )
        if not report.passed:
            logger.error(
                "Evaluation outcome failed safety invariant verification",
                extra={"call_id": payload.call_id, "failures": report.violations},
            )
            raise InvariantViolationError(report.violations)
        return outcome

    @staticmethod
    def _build_call_with_audit(
        payload: CallAuditRequest,
        outcome: EvaluationOutcome,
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
            )
            for finding in outcome.findings
        ]

        audit_result = AuditResult(
            call_id=payload.call_id,
            risk_score=outcome.risk_score,
            risk_level=outcome.risk_level,
            total_violations=len(violations),
            audit_status=outcome.audit_status,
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
        outcome = self._evaluate_and_verify(payload)
        call, _audit = self._build_call_with_audit(payload, outcome)

        try:
            db.add(call)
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
            },
        )
        return self._masking_service.mask_call_detail(
            CallDetailResponse.model_validate(call)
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
        new_items: list[tuple[CallAuditRequest, Call, AuditResult]] = []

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

            eval_outcome = self._evaluate_and_verify(item)
            call, audit_result = self._build_call_with_audit(item, eval_outcome)
            new_items.append((item, call, audit_result))

        if new_items:
            try:
                db.add_all([call for _item, call, _audit in new_items])
                db.commit()
                for _item, call, audit_result in new_items:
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
                    for item, _call, _audit in new_items:
                        eval_outcome = self._evaluate_and_verify(item)
                        fresh_call, fresh_audit = self._build_call_with_audit(
                            item, eval_outcome
                        )
                        try:
                            with db.begin_nested():
                                db.add(fresh_call)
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
            if filters.risk_level is not None:
                count_stmt = count_stmt.join(Call.audit_result).where(
                    AuditResult.risk_level == filters.risk_level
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
