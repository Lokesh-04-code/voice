"""Service layer for exporting audit reports as CSV."""

import csv
import io
from collections.abc import Iterator

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.services.filters import CallFilterParams, build_filtered_calls_query
from app.utils.exceptions import DatabaseOperationError
from app.utils.logger import get_logger

logger = get_logger(__name__)

CSV_HEADERS = [
    "call_id",
    "customer_id",
    "agent_id",
    "duration",
    "processing_status",
    "call_created_at",
    "audit_id",
    "risk_score",
    "risk_level",
    "total_violations",
    "audit_status",
    "audit_created_at",
    "violation_categories",
]


class ReportService:
    """Generates downloadable CSV audit reports."""

    def export_csv(self, db: Session, filters: CallFilterParams) -> Iterator[str]:
        """Query matching calls and yield CSV-formatted rows."""
        try:
            stmt = build_filtered_calls_query(filters, include_violations=True)
            calls = list(db.scalars(stmt).unique().all())
        except SQLAlchemyError as exc:
            logger.error("Database error exporting CSV report", extra={"error": str(exc)})
            raise DatabaseOperationError("Failed to export audit report.") from exc

        def _row_generator() -> Iterator[str]:
            buffer = io.StringIO()
            writer = csv.writer(buffer)
            writer.writerow(CSV_HEADERS)
            yield buffer.getvalue()
            buffer.seek(0)
            buffer.truncate(0)

            for call in calls:
                audit = call.audit_result
                categories = (
                    ";".join(v.category for v in audit.violations)
                    if audit and audit.violations
                    else ""
                )
                writer.writerow(
                    [
                        call.call_id,
                        call.customer_id,
                        call.agent_id,
                        call.duration,
                        call.processing_status,
                        call.created_at.isoformat(),
                        audit.audit_id if audit else "",
                        audit.risk_score if audit else "",
                        audit.risk_level if audit else "",
                        audit.total_violations if audit else 0,
                        audit.audit_status if audit else "",
                        audit.created_at.isoformat() if audit else "",
                        categories,
                    ]
                )
                yield buffer.getvalue()
                buffer.seek(0)
                buffer.truncate(0)

        return _row_generator()
