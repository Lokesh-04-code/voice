"""Comprehensive Stage 2 API tests using Pytest and HTTPX."""

import csv
import io
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from app.database import get_db
from app.models.db_models import AuditResult, Call, Violation


def _sample_call_payload(
    call_id: str = "call-001",
    customer_id: str = "cust-101",
    agent_id: str = "agent-alpha",
    duration: float = 125.5,
    created_at: str | None = None,
) -> dict:
    payload: dict = {
        "call_id": call_id,
        "customer_id": customer_id,
        "agent_id": agent_id,
        "duration": duration,
        "transcript": [
            {"speaker": "agent", "text": "Hello, how can I help you today?", "timestamp": 0.5},
            {"speaker": "customer", "text": "I want to check my loan status.", "timestamp": 4.2},
        ],
    }
    if created_at is not None:
        payload["created_at"] = created_at
    return payload


def test_single_call_ingestion_and_detail_retrieval(api_client: httpx.Client) -> None:
    """Verify POST /api/v1/calls/audit persists call & baseline audit and GET retrieves it."""
    payload = _sample_call_payload(call_id="call-single-1")
    response = api_client.post("/api/v1/calls/audit", json=payload)
    assert response.status_code == 201
    data = response.json()
    assert data["call_id"] == "call-single-1"
    assert data["processing_status"] == "audited"
    assert data["audit_result"]["risk_score"] == 0.0
    assert data["audit_result"]["risk_level"] == "low"
    assert data["audit_result"]["audit_status"] == "safe"
    assert data["audit_result"]["total_violations"] == 0

    detail_resp = api_client.get("/api/v1/calls/call-single-1")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["call_id"] == "call-single-1"
    assert len(detail["transcript"]) == 2
    assert detail["audit_result"]["audit_id"] == data["audit_result"]["audit_id"]


def test_get_call_not_found(api_client: httpx.Client) -> None:
    """Verify GET /api/v1/calls/{call_id} returns 404 when missing."""
    response = api_client.get("/api/v1/calls/non-existent-call")
    assert response.status_code == 404
    assert response.json()["code"] == "CALL_NOT_FOUND"


def test_batch_ingestion_and_max_batch_size(api_client: httpx.Client) -> None:
    """Verify POST /api/v1/calls/batch processes valid calls and enforces max_batch_size."""
    batch_payload = {
        "calls": [
            _sample_call_payload(call_id=f"batch-{i}", agent_id="agent-batch")
            for i in range(1, 4)
        ]
    }
    response = api_client.post("/api/v1/calls/batch", json=batch_payload)
    assert response.status_code == 201
    body = response.json()
    assert body["total_submitted"] == 3
    assert body["created_count"] == 3
    assert body["duplicate_count"] == 0
    assert all(item["status"] == "created" for item in body["results"])

    # Exceeds test_app max_batch_size=5
    oversized = {
        "calls": [_sample_call_payload(call_id=f"over-{i}") for i in range(6)]
    }
    over_resp = api_client.post("/api/v1/calls/batch", json=oversized)
    assert over_resp.status_code == 422
    assert over_resp.json()["code"] == "BATCH_LIMIT_EXCEEDED"


def test_validation_errors_invalid_transcript_and_missing_fields(api_client: httpx.Client) -> None:
    """Verify validation rejects empty transcripts, bad roles, bad duration, and missing fields."""
    # Empty transcript
    bad_empty = _sample_call_payload(call_id="bad-1")
    bad_empty["transcript"] = []
    assert api_client.post("/api/v1/calls/audit", json=bad_empty).status_code == 422

    # Invalid speaker role
    bad_role = _sample_call_payload(call_id="bad-2")
    bad_role["transcript"] = [{"speaker": "system", "text": "hello"}]
    assert api_client.post("/api/v1/calls/audit", json=bad_role).status_code == 422

    # Negative duration
    bad_duration = _sample_call_payload(call_id="bad-3", duration=-10)
    assert api_client.post("/api/v1/calls/audit", json=bad_duration).status_code == 422

    # Missing required field (agent_id)
    missing_field = _sample_call_payload(call_id="bad-4")
    del missing_field["agent_id"]
    resp = api_client.post("/api/v1/calls/audit", json=missing_field)
    assert resp.status_code == 422
    assert resp.json()["code"] == "VALIDATION_ERROR"


def test_duplicate_call_id_idempotency(
    api_client: httpx.Client,
    test_session_factory: sessionmaker[Session],
) -> None:
    """Verify duplicate call_id returns 409 on single audit and skips duplicates in batch."""
    payload = _sample_call_payload(call_id="dup-call-1")
    first = api_client.post("/api/v1/calls/audit", json=payload)
    assert first.status_code == 201

    second = api_client.post("/api/v1/calls/audit", json=payload)
    assert second.status_code == 409
    assert second.json()["code"] == "DUPLICATE_CALL_ID"
    assert second.json()["call_id"] == "dup-call-1"

    # Batch containing 1 existing + 1 new call_id
    batch_resp = api_client.post(
        "/api/v1/calls/batch",
        json={
            "calls": [
                _sample_call_payload(call_id="dup-call-1"),
                _sample_call_payload(call_id="dup-call-2"),
            ]
        },
    )
    assert batch_resp.status_code == 201
    batch_data = batch_resp.json()
    assert batch_data["created_count"] == 1
    assert batch_data["duplicate_count"] == 1
    statuses = {r["call_id"]: r["status"] for r in batch_data["results"]}
    assert statuses == {"dup-call-1": "duplicate", "dup-call-2": "created"}

    # Duplicate call_id within the same batch payload is rejected at validation
    dup_in_batch = api_client.post(
        "/api/v1/calls/batch",
        json={
            "calls": [
                _sample_call_payload(call_id="same-id"),
                _sample_call_payload(call_id="same-id"),
            ]
        },
    )
    assert dup_in_batch.status_code == 422

    with test_session_factory() as db:
        count = len(db.scalars(select(Call.call_id)).all())
        assert count == 2


def test_concurrent_duplicate_submissions(
    test_app: FastAPI,
    test_session_factory: sessionmaker[Session],
) -> None:
    """Verify concurrent threads submitting the same call_id never create duplicate rows."""
    payload = _sample_call_payload(call_id="concurrent-call-1")

    def _submit() -> int:
        with TestClient(test_app) as client:
            resp = client.post("/api/v1/calls/audit", json=payload)
            return resp.status_code

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda _i: _submit(), range(6)))

    assert results.count(201) == 1
    assert results.count(409) == 5

    with test_session_factory() as db:
        rows = db.scalars(select(Call).where(Call.call_id == "concurrent-call-1")).all()
        assert len(rows) == 1


def _seed_mixed_audit_records(db: Session) -> None:
    """Insert deterministic mixed-risk records to verify filtering, analytics, and CSV."""
    entries = [
        ("c-1", "agent-a", "2026-12-01T10:00:00Z", 15.0, "low", "safe", []),
        (
            "c-2",
            "agent-a",
            "2026-12-02T12:00:00Z",
            65.0,
            "high",
            "unsafe",
            [("pii_leakage", "high", "POL-PII-1")],
        ),
        (
            "c-3",
            "agent-b",
            "2026-12-03T15:30:00Z",
            95.0,
            "critical",
            "unsafe",
            [
                ("policy_breach", "critical", "POL-SEC-1"),
                ("pii_leakage", "critical", "POL-PII-2"),
            ],
        ),
        ("c-4", "agent-b", "2026-12-04T09:00:00Z", 35.0, "medium", "unsafe", [("tone", "medium", "POL-TONE-1")]),
    ]
    for cid, aid, ts, score, level, status_str, viols in entries:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        call = Call(
            call_id=cid,
            customer_id=f"cust-{cid}",
            agent_id=aid,
            duration=60.0,
            transcript=[{"speaker": "customer", "text": "test"}],
            created_at=dt,
            processing_status="audited",
        )
        audit = AuditResult(
            call_id=cid,
            risk_score=score,
            risk_level=level,
            total_violations=len(viols),
            audit_status=status_str,
            created_at=dt,
            violations=[
                Violation(
                    category=cat,
                    severity=sev,
                    evidence="sample evidence",
                    policy_id=pid,
                    recommended_action="review",
                )
                for cat, sev, pid in viols
            ],
        )
        call.audit_result = audit
        db.add(call)
    db.commit()


def test_call_history_pagination_and_filtering(
    api_client: httpx.Client,
    test_session_factory: sessionmaker[Session],
) -> None:
    """Verify pagination and risk_level, agent_id, and date-range filters."""
    with test_session_factory() as db:
        _seed_mixed_audit_records(db)

    # Pagination
    p1 = api_client.get("/api/v1/calls", params={"page": 1, "page_size": 2})
    assert p1.status_code == 200
    d1 = p1.json()
    assert d1["total"] == 4
    assert d1["total_pages"] == 2
    assert len(d1["items"]) == 2
    assert [item["call_id"] for item in d1["items"]] == ["c-4", "c-3"]

    # Filter by agent_id
    by_agent = api_client.get("/api/v1/calls", params={"agent_id": "agent-a"})
    assert by_agent.status_code == 200
    assert {item["call_id"] for item in by_agent.json()["items"]} == {"c-1", "c-2"}

    # Filter by risk_level
    by_risk = api_client.get("/api/v1/calls", params={"risk_level": "critical"})
    assert by_risk.status_code == 200
    assert [item["call_id"] for item in by_risk.json()["items"]] == ["c-3"]

    # Filter by date range
    by_date = api_client.get(
        "/api/v1/calls",
        params={"start_date": "2026-12-02", "end_date": "2026-12-03"},
    )
    assert by_date.status_code == 200
    assert {item["call_id"] for item in by_date.json()["items"]} == {"c-2", "c-3"}

    # Invalid date range
    bad_range = api_client.get(
        "/api/v1/calls",
        params={"start_date": "2026-12-05", "end_date": "2026-12-01"},
    )
    assert bad_range.status_code == 422


def test_analytics_calculations(
    api_client: httpx.Client,
    test_session_factory: sessionmaker[Session],
) -> None:
    """Verify GET /api/v1/analytics computes accurate metrics from DB records."""
    empty_resp = api_client.get("/api/v1/analytics")
    assert empty_resp.status_code == 200
    assert empty_resp.json() == {
        "total_calls": 0,
        "audited_calls": 0,
        "safe_calls": 0,
        "unsafe_calls": 0,
        "critical_violations": 0,
        "average_risk_score": 0.0,
        "violation_distribution": {},
        "risk_level_distribution": {"low": 0, "medium": 0, "high": 0, "critical": 0},
    }

    with test_session_factory() as db:
        _seed_mixed_audit_records(db)

    resp = api_client.get("/api/v1/analytics")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_calls"] == 4
    assert data["audited_calls"] == 4
    assert data["safe_calls"] == 1
    assert data["unsafe_calls"] == 3
    assert data["critical_violations"] == 2
    assert data["average_risk_score"] == 52.5
    assert data["violation_distribution"] == {
        "pii_leakage": 2,
        "policy_breach": 1,
        "tone": 1,
    }
    assert data["risk_level_distribution"] == {
        "low": 1,
        "medium": 1,
        "high": 1,
        "critical": 1,
    }


def test_csv_export(
    api_client: httpx.Client,
    test_session_factory: sessionmaker[Session],
) -> None:
    """Verify GET /api/v1/reports/export streams valid CSV with headers and rows."""
    with test_session_factory() as db:
        _seed_mixed_audit_records(db)

    resp = api_client.get("/api/v1/reports/export", params={"agent_id": "agent-b"})
    assert resp.status_code == 200
    assert "text/csv" in resp.headers["content-type"]
    assert "voiceguard_audit_report.csv" in resp.headers["content-disposition"]

    rows = list(csv.DictReader(io.StringIO(resp.text)))
    assert len(rows) == 2
    assert [r["call_id"] for r in rows] == ["c-4", "c-3"]
    assert rows[1]["risk_level"] == "critical"
    assert "policy_breach" in rows[1]["violation_categories"]
    assert "pii_leakage" in rows[1]["violation_categories"]


def test_database_failure_handling(test_app: FastAPI) -> None:
    """Verify unexpected SQLAlchemy errors return 503 DATABASE_ERROR safely."""

    class _FailingSession:
        def add(self, *_args, **_kwargs) -> None:
            pass

        def commit(self) -> None:
            raise OperationalError("SELECT 1", {}, Exception("simulated disk I/O error"))

        def rollback(self) -> None:
            pass

        def scalar(self, *_args, **_kwargs):
            raise OperationalError("SELECT 1", {}, Exception("simulated disk I/O error"))

        def scalars(self, *_args, **_kwargs):
            raise OperationalError("SELECT 1", {}, Exception("simulated disk I/O error"))

        def execute(self, *_args, **_kwargs):
            raise OperationalError("SELECT 1", {}, Exception("simulated disk I/O error"))

        def close(self) -> None:
            pass

    def _failing_db():
        yield _FailingSession()

    test_app.dependency_overrides[get_db] = _failing_db
    with TestClient(test_app) as client:
        ingest_resp = client.post("/api/v1/calls/audit", json=_sample_call_payload())
        assert ingest_resp.status_code == 503
        assert ingest_resp.json()["code"] == "DATABASE_ERROR"

        analytics_resp = client.get("/api/v1/analytics")
        assert analytics_resp.status_code == 503
        assert analytics_resp.json()["code"] == "DATABASE_ERROR"

        export_resp = client.get("/api/v1/reports/export")
        assert export_resp.status_code == 503
        assert export_resp.json()["code"] == "DATABASE_ERROR"
