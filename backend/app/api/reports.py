"""Audit reporting and export API endpoints."""

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.dependencies import get_call_filter_params, get_report_service
from app.database import get_db
from app.services.filters import CallFilterParams
from app.services.report_service import ReportService

router = APIRouter(prefix="/reports", tags=["Reports"])


@router.get(
    "/export",
    summary="Export audit results as CSV",
    responses={
        200: {
            "content": {"text/csv": {}},
            "description": "CSV export of audited call records.",
        }
    },
)
def export_audit_report(
    filters: CallFilterParams = Depends(get_call_filter_params),
    db: Session = Depends(get_db),
    report_service: ReportService = Depends(get_report_service),
) -> StreamingResponse:
    """Export filtered audit results as a downloadable CSV file."""
    csv_stream = report_service.export_csv(db, filters)
    return StreamingResponse(
        csv_stream,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="voiceguard_audit_report.csv"'
        },
    )
