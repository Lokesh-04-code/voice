"""Part 9: Automated tests for dataset verification, benchmark metrics, and DB isolation."""

import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.api import benchmarks as benchmarks_api
from app.database import _build_engine, init_db
from app.engine.invariant_checker import InvariantChecker
from app.services.audit_service import AuditService
from app.models.schemas import BatchAuditRequest, CallAuditRequest
from benchmark.benchmark_api import BENCHMARK_DB_PATH
from benchmark.benchmark_engine import run_engine_benchmark
from benchmark.generate_calls import (
    DEFAULT_OUTPUT_PATH,
    generate_synthetic_dataset,
    load_dataset_jsonl,
)
from benchmark.metrics import compute_classification_metrics, compute_latency_stats, compute_percentile
from sqlalchemy.orm import sessionmaker


def test_dataset_100k_count_uniqueness_reproducibility_and_labels() -> None:
    """Verify 100k dataset count, unique call_ids, seed=42 reproducibility, and valid labels."""
    ds1 = generate_synthetic_dataset(seed=42, total_calls=100_000)
    ds2 = generate_synthetic_dataset(seed=42, total_calls=100_000)
    assert len(ds1) == 100_000
    assert ds1 == ds2

    call_ids = [r["payload"]["call_id"] for r in ds1]
    assert len(set(call_ids)) == 100_000

    valid_statuses = {"safe", "unsafe", "invalid"}
    malformed_count = 0
    for rec in ds1:
        assert rec["expected_audit_status"] in valid_statuses
        assert isinstance(rec["expected_violation_categories"], list)
        if rec["is_malformed"]:
            malformed_count += 1
            assert rec["expected_audit_status"] == "invalid"
        else:
            assert rec["expected_audit_status"] in {"safe", "unsafe"}

    assert malformed_count == 2_000

    # Also verify existing synthetic_calls.jsonl on disk if present
    if DEFAULT_OUTPUT_PATH.exists():
        disk_records = load_dataset_jsonl(DEFAULT_OUTPUT_PATH)
        assert len(disk_records) == 100_000
        assert len({r["payload"]["call_id"] for r in disk_records}) == 100_000


def test_classification_and_percentile_calculations() -> None:
    """Verify precision, recall, F1, and latency percentile calculations."""
    m = compute_classification_metrics(tp=80, fp=20, tn=880, fn=20)
    assert m["precision"] == 0.8
    assert m["recall"] == 0.8
    assert m["f1_score"] == 0.8

    zero_m = compute_classification_metrics(tp=0, fp=0, tn=10, fn=0)
    assert zero_m["precision"] == 0.0
    assert zero_m["recall"] == 0.0
    assert zero_m["f1_score"] == 0.0

    values = [float(i) for i in range(1, 101)]
    stats = compute_latency_stats(values)
    assert stats["min_ms"] == 1.0
    assert stats["max_ms"] == 100.0
    assert stats["avg_ms"] == 50.5
    assert stats["p50_ms"] == compute_percentile(values, 50.0) == 50.5
    assert stats["p95_ms"] == 95.05
    assert stats["p99_ms"] == 99.01


def test_engine_benchmark_structure_1000_records() -> None:
    """Verify run_engine_benchmark structure and concurrent consistency on 1,000 records."""
    sample = generate_synthetic_dataset(seed=42, total_calls=1000)
    res = run_engine_benchmark(sample, workers=4)

    assert res["total_records"] == 1000
    assert res["sequential"]["throughput_calls_per_sec"] > 0
    assert res["concurrent"]["throughput_calls_per_sec"] > 0
    assert res["concurrent"]["consistency_mismatches"] == 0
    assert "grouped_evaluation" in res["detection_quality"]
    assert set(res["detection_quality"]["grouped_evaluation"].keys()) == {
        "financial_guarantees",
        "pii_exposure",
        "privacy_violations",
        "harmful_language",
        "multiple_violations",
    }


def test_benchmark_database_isolation_duplicate_prevention_and_audit_completeness(
    tmp_path: Path,
) -> None:
    """Verify benchmark DB isolation, duplicate prevention, and zero missing audits."""
    app_db = (PROJECT_ROOT / "backend" / "voiceguard.db").resolve()
    assert BENCHMARK_DB_PATH.resolve() != app_db

    isolated_db = tmp_path / "isolated_bench.db"
    engine = _build_engine(f"sqlite:///{isolated_db.as_posix()}")
    init_db(target_engine=engine)
    SessionCls = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    sample = generate_synthetic_dataset(seed=42, total_calls=100)
    valid_reqs = [
        CallAuditRequest.model_validate(r["payload"])
        for r in sample
        if not r["is_malformed"]
    ][:20]

    service = AuditService()
    try:
        with SessionCls() as db:
            # Batch ingest 20 calls, then re-submit 5 duplicates in second batch
            b1 = service.audit_batch(
                db,
                BatchAuditRequest(calls=valid_reqs),
                max_batch_size=500,
            )
            assert b1.created_count == 20
            assert b1.duplicate_count == 0

            b2 = service.audit_batch(
                db,
                BatchAuditRequest(calls=valid_reqs[:5]),
                max_batch_size=500,
            )
            assert b2.created_count == 0
            assert b2.duplicate_count == 5

            integrity = InvariantChecker().verify_database_integrity(db)
            assert integrity.passed is True
            assert integrity.failed_invariants == 0
    finally:
        engine.dispose()


def test_benchmarks_latest_endpoint(
    api_client: TestClient,
    tmp_path: Path,
    monkeypatch,
) -> None:
    """Verify GET /api/v1/benchmarks/latest returns pending, 200 JSON, and 500 on corruption."""
    missing_path = tmp_path / "missing_summary.json"
    monkeypatch.setattr(benchmarks_api, "get_benchmark_summary_path", lambda: missing_path)
    pending_resp = api_client.get("/api/v1/benchmarks/latest")
    assert pending_resp.status_code == 200
    assert pending_resp.json()["status"] == "pending"

    corrupt_path = tmp_path / "corrupt_summary.json"
    corrupt_path.write_text("{not valid json", encoding="utf-8")
    monkeypatch.setattr(benchmarks_api, "get_benchmark_summary_path", lambda: corrupt_path)
    assert api_client.get("/api/v1/benchmarks/latest").status_code == 500

    sample_summary = {"dataset": {"total_records": 100000}, "engine_benchmark": {}}
    present_path = tmp_path / "present_summary.json"
    present_path.write_text(json.dumps(sample_summary), encoding="utf-8")
    monkeypatch.setattr(benchmarks_api, "get_benchmark_summary_path", lambda: present_path)
    ok = api_client.get("/api/v1/benchmarks/latest")
    assert ok.status_code == 200
    body = ok.json()
    assert body["status"] == "available"
    assert body["dataset"]["total_records"] == 100000
