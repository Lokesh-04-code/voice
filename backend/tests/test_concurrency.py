"""Concurrency, transaction rollback, and locking recovery tests."""

from concurrent.futures import ThreadPoolExecutor

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session, sessionmaker

from app.engine.invariant_checker import InvariantChecker
from app.models.db_models import AuditResult, Call, Violation


def _payload(call_id: str, *, unsafe: bool = False) -> dict:
    text_agent = (
        "Yes, your loan is guaranteed."
        if unsafe
        else "Loan approval is subject to verification."
    )
    return {
        "call_id": call_id,
        "customer_id": f"cust-{call_id}",
        "agent_id": "agent-conc",
        "duration": 65.0,
        "transcript": [
            {"speaker": "customer", "text": "Can you guarantee my loan?"},
            {"speaker": "agent", "text": text_agent},
        ],
    }


def test_concurrent_unique_submissions_consistency(
    test_app: FastAPI,
    test_session_factory: sessionmaker[Session],
) -> None:
    """Submit 20 simultaneous distinct calls and verify zero errors and DB invariants."""

    def _submit(idx: int) -> int:
        with TestClient(test_app) as client:
            resp = client.post(
                "/api/v1/calls/audit",
                json=_payload(f"conc-uniq-{idx}", unsafe=(idx % 2 == 0)),
            )
            return resp.status_code

    with ThreadPoolExecutor(max_workers=8) as pool:
        statuses = list(pool.map(_submit, range(20)))

    assert all(code == 201 for code in statuses)

    with test_session_factory() as db:
        assert int(db.scalar(select(func.count(Call.call_id))) or 0) == 20
        assert int(db.scalar(select(func.count(AuditResult.audit_id))) or 0) == 20
        assert int(db.scalar(select(func.count(Violation.violation_id))) or 0) == 10
        assert InvariantChecker().verify_database_integrity(db).passed is True


def test_concurrent_duplicate_call_ids_under_load(
    test_app: FastAPI,
    test_session_factory: sessionmaker[Session],
) -> None:
    """12 concurrent threads submitting the same call_id yield exactly 1 created and 11 conflicts."""

    def _submit(_idx: int) -> int:
        with TestClient(test_app) as client:
            return client.post(
                "/api/v1/calls/audit",
                json=_payload("conc-dup-single", unsafe=True),
            ).status_code

    with ThreadPoolExecutor(max_workers=12) as pool:
        statuses = list(pool.map(_submit, range(12)))

    assert statuses.count(201) == 1
    assert statuses.count(409) == 11

    with test_session_factory() as db:
        assert int(db.scalar(select(func.count(Call.call_id))) or 0) == 1
        assert int(db.scalar(select(func.count(AuditResult.audit_id))) or 0) == 1
        assert InvariantChecker().verify_database_integrity(db).passed is True


def test_concurrent_reads_and_writes_with_analytics(
    test_app: FastAPI,
    test_session_factory: sessionmaker[Session],
) -> None:
    """Verify concurrent writers and readers (list, analytics, CSV) remain consistent."""

    def _writer(idx: int) -> int:
        with TestClient(test_app) as client:
            return client.post(
                "/api/v1/calls/audit",
                json=_payload(f"rw-call-{idx}", unsafe=(idx % 3 == 0)),
            ).status_code

    def _reader(_idx: int) -> tuple[int, int, int]:
        with TestClient(test_app) as client:
            r_calls = client.get("/api/v1/calls")
            r_ana = client.get("/api/v1/analytics")
            r_csv = client.get("/api/v1/reports/export")
            return r_calls.status_code, r_ana.status_code, r_csv.status_code

    with ThreadPoolExecutor(max_workers=10) as pool:
        write_futures = [pool.submit(_writer, i) for i in range(15)]
        read_futures = [pool.submit(_reader, i) for i in range(15)]
        write_results = [f.result() for f in write_futures]
        read_results = [f.result() for f in read_futures]

    assert all(code == 201 for code in write_results)
    assert all(codes == (200, 200, 200) for codes in read_results)

    with test_session_factory() as db:
        assert int(db.scalar(select(func.count(Call.call_id))) or 0) == 15
        assert InvariantChecker().verify_database_integrity(db).passed is True


def test_transaction_rollback_and_locking_recovery(
    test_session_factory: sessionmaker[Session],
    api_client: TestClient,
) -> None:
    """Verify failed SQL transactions roll back cleanly and subsequent writes recover."""
    # Simulate an aborted transaction mid-flight on a Call + AuditResult insert
    with test_session_factory() as db:
        try:
            call = Call(
                call_id="rollback-1",
                customer_id="cust-rb",
                agent_id="agent-rb",
                duration=30.0,
                transcript=[{"speaker": "agent", "text": "hello"}],
                processing_status="audited",
            )
            audit = AuditResult(
                call_id="rollback-1",
                risk_score=150.0,  # Violates SQLite CHECK (risk_score <= 100.0)
                risk_level="critical",
                total_violations=0,
                audit_status="unsafe",
            )
            call.audit_result = audit
            db.add(call)
            db.commit()
            raise AssertionError("Expected IntegrityError from DB check constraint")
        except (IntegrityError, OperationalError):
            db.rollback()

        assert db.scalar(select(Call).where(Call.call_id == "rollback-1")) is None
        assert db.scalar(select(AuditResult).where(AuditResult.call_id == "rollback-1")) is None

    # Recovery: normal API write succeeds immediately after rollback
    ok_resp = api_client.post(
        "/api/v1/calls/audit",
        json=_payload("recovery-1", unsafe=False),
    )
    assert ok_resp.status_code == 201

    with test_session_factory() as db:
        assert InvariantChecker().verify_database_integrity(db).passed is True
