"""Part 3 & Part 4: End-to-End HTTP API, Database, and Daily Traffic Burst Benchmark."""

import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database import _build_engine
from app.engine.invariant_checker import InvariantChecker
from app.models.db_models import AuditResult, Call
from benchmark.generate_calls import (
    DEFAULT_OUTPUT_PATH,
    generate_synthetic_dataset,
    load_dataset_jsonl,
)
from benchmark.metrics import ResourceMonitor, compute_latency_stats

RESULTS_DIR = Path(__file__).resolve().parent / "results"
BENCHMARK_DB_PATH = RESULTS_DIR / "benchmark_api.db"
BENCHMARK_PORT = 8019


def _wait_for_server(base_url: str, timeout_sec: float = 20.0) -> None:
    deadline = time.perf_counter() + timeout_sec
    while time.perf_counter() < deadline:
        try:
            resp = httpx.get(f"{base_url}/health", timeout=2.0)
            if resp.status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.25)
    raise RuntimeError(f"Benchmark Uvicorn server did not become ready at {base_url}")


def _remove_db_files(db_path: Path) -> None:
    for suffix in ("", "-wal", "-shm", "-journal"):
        candidate = Path(f"{db_path}{suffix}")
        if candidate.exists():
            candidate.unlink()


def _send_single_requests(
    base_url: str,
    records: list[dict[str, Any]],
    *,
    workers: int,
    pace_rps: float | None = None,
) -> dict[str, Any]:
    latencies_ms: list[float] = []
    success_count = 0
    failed_count = 0
    status_codes: dict[int, int] = {}

    def _post_batch_chunk(chunk: list[dict[str, Any]]) -> list[tuple[int, float]]:
        outcomes: list[tuple[int, float]] = []
        with httpx.Client(base_url=base_url, timeout=15.0) as client:
            for rec in chunk:
                t0 = time.perf_counter_ns()
                try:
                    resp = client.post("/api/v1/calls/audit", json=rec["payload"])
                    code = resp.status_code
                except httpx.HTTPError:
                    code = 0
                ms = (time.perf_counter_ns() - t0) / 1_000_000.0
                outcomes.append((code, ms))
                if pace_rps and pace_rps > 0:
                    target_interval = workers / pace_rps
                    remaining = target_interval - (ms / 1000.0)
                    if remaining > 0:
                        time.sleep(remaining)
        return outcomes

    chunk_size = max(1, (len(records) + workers - 1) // workers)
    chunks = [records[i : i + chunk_size] for i in range(0, len(records), chunk_size)]

    t_start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for chunk_outcomes in pool.map(_post_batch_chunk, chunks):
            for code, ms in chunk_outcomes:
                latencies_ms.append(ms)
                status_codes[code] = status_codes.get(code, 0) + 1
                if code == 201:
                    success_count += 1
                else:
                    failed_count += 1
    total_sec = time.perf_counter() - t_start

    return {
        "submitted": len(records),
        "workers": workers,
        "target_rps": pace_rps,
        "successful_requests": success_count,
        "failed_requests": failed_count,
        "status_codes": status_codes,
        "total_time_sec": round(total_sec, 4),
        "throughput_calls_per_sec": round(len(records) / total_sec, 2),
        "latency": compute_latency_stats(latencies_ms),
    }


def _send_batch_requests(
    base_url: str,
    valid_records: list[dict[str, Any]],
    *,
    batch_size: int = 500,
    workers: int = 2,
) -> dict[str, Any]:
    batches = [
        [r["payload"] for r in valid_records[i : i + batch_size]]
        for i in range(0, len(valid_records), batch_size)
    ]
    latencies_ms: list[float] = []
    created_calls = 0
    failed_batches = 0

    def _post_one(batch_payloads: list[dict[str, Any]]) -> tuple[bool, int, float]:
        with httpx.Client(base_url=base_url, timeout=60.0) as client:
            t0 = time.perf_counter_ns()
            try:
                resp = client.post(
                    "/api/v1/calls/batch",
                    json={"calls": batch_payloads},
                )
                ms = (time.perf_counter_ns() - t0) / 1_000_000.0
                if resp.status_code == 201:
                    return True, int(resp.json().get("created_count", 0)), ms
                return False, 0, ms
            except httpx.HTTPError:
                ms = (time.perf_counter_ns() - t0) / 1_000_000.0
                return False, 0, ms

    t_start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for ok, count, ms in pool.map(_post_one, batches):
            latencies_ms.append(ms)
            if ok:
                created_calls += count
            else:
                failed_batches += 1
    total_sec = time.perf_counter() - t_start

    return {
        "batches_submitted": len(batches),
        "batch_size": batch_size,
        "workers": workers,
        "calls_created": created_calls,
        "failed_batches": failed_batches,
        "total_time_sec": round(total_sec, 4),
        "throughput_calls_per_sec": round(created_calls / total_sec, 2) if total_sec > 0 else 0.0,
        "batch_http_latency": compute_latency_stats(latencies_ms),
    }


def run_api_benchmark(
    records: list[dict[str, Any]],
    *,
    single_valid_count: int = 1000,
    single_malformed_count: int = 40,
    batch_valid_count: int = 5000,
    engine_avg_ms: float = 0.0,
) -> dict[str, Any]:
    """Run live HTTP + SQLite API benchmarks against an isolated benchmark DB."""
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    _remove_db_files(BENCHMARK_DB_PATH)

    valid_pool = [r for r in records if not r["is_malformed"]]
    malformed_pool = [r for r in records if r["is_malformed"]]

    # Partition strictly disjoint subsets so every call_id submitted is unique.
    cursor = 0
    single_valid = valid_pool[cursor : cursor + single_valid_count]
    cursor += single_valid_count
    single_mixed = single_valid + malformed_pool[:single_malformed_count]

    normal_traffic_slice = valid_pool[cursor : cursor + 20]
    cursor += 20
    burst_5x_slice = valid_pool[cursor : cursor + 100]
    cursor += 100
    burst_10x_slice = valid_pool[cursor : cursor + 200]
    cursor += 200

    batch_slice = valid_pool[cursor : cursor + batch_valid_count]

    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite:///{BENCHMARK_DB_PATH.as_posix()}"
    env["LOG_LEVEL"] = "WARNING"
    env["ENVIRONMENT"] = "test"

    base_url = f"http://127.0.0.1:{BENCHMARK_PORT}"
    server_proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(BENCHMARK_PORT),
            "--log-level",
            "warning",
        ],
        cwd=str(BACKEND_DIR),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        _wait_for_server(base_url)

        with ResourceMonitor(pid=server_proc.pid) as server_mon:
            # 1. Single-call mixed workload (controlled concurrency=4)
            single_c4 = _send_single_requests(base_url, single_mixed, workers=4)

            # 2. Explicit duplicate prevention check (re-submitting 50 existing IDs concurrently)
            duplicate_probe = _send_single_requests(
                base_url,
                single_valid[:50],
                workers=4,
            )

            # 3. Daily traffic & burst simulations (100k/day = 1.1574 req/s avg)
            normal_1x = _send_single_requests(
                base_url,
                normal_traffic_slice,
                workers=1,
                pace_rps=2.0,
            )
            burst_5x = _send_single_requests(
                base_url,
                burst_5x_slice,
                workers=4,
                pace_rps=6.0,
            )
            burst_10x = _send_single_requests(
                base_url,
                burst_10x_slice,
                workers=8,
                pace_rps=12.0,
            )

            # 4. Batch endpoint benchmark
            batch_res = _send_batch_requests(
                base_url,
                batch_slice,
                batch_size=500,
                workers=2,
            )

        server_resources = server_mon.snapshot()
    finally:
        server_proc.terminate()
        try:
            server_proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server_proc.kill()

    # Verify DB state & measure size using isolated benchmark engine
    db_engine = _build_engine(f"sqlite:///{BENCHMARK_DB_PATH.as_posix()}")
    SessionCls = sessionmaker(bind=db_engine)
    try:
        with SessionCls() as db:
            persisted_calls = int(db.scalar(select(func.count(Call.call_id))) or 0)
            persisted_audits = int(db.scalar(select(func.count(AuditResult.audit_id))) or 0)
            distinct_calls = int(
                db.scalar(select(func.count(func.distinct(Call.call_id)))) or 0
            )
            db_integrity = InvariantChecker().verify_database_integrity(db).to_dict()
    finally:
        db_engine.dispose()

    db_size_bytes = sum(
        Path(f"{BENCHMARK_DB_PATH}{ext}").stat().st_size
        for ext in ("", "-wal", "-shm")
        if Path(f"{BENCHMARK_DB_PATH}{ext}").exists()
    )

    expected_accepted = (
        single_c4["successful_requests"]
        + normal_1x["successful_requests"]
        + burst_5x["successful_requests"]
        + burst_10x["successful_requests"]
        + batch_res["calls_created"]
    )
    avg_http_ms = single_c4["latency"]["avg_ms"]
    db_overhead_ms = round(max(0.0, avg_http_ms - engine_avg_ms), 4)

    daily_avg_rps = round(100_000 / 86_400, 4)

    return {
        "benchmark_db_path": str(BENCHMARK_DB_PATH),
        "single_call_api": single_c4,
        "duplicate_prevention_probe": {
            "submitted": duplicate_probe["submitted"],
            "rejected_409": duplicate_probe["status_codes"].get(409, 0),
            "unexpected_created": duplicate_probe["successful_requests"],
        },
        "batch_api": batch_res,
        "daily_traffic_model": {
            "target_daily_calls": 100_000,
            "average_calls_per_sec": daily_avg_rps,
            "burst_5x_calls_per_sec": round(daily_avg_rps * 5, 4),
            "burst_10x_calls_per_sec": round(daily_avg_rps * 10, 4),
            "note": (
                "100,000 daily calls equals ~1.16 req/s average over 24 hours, "
                "not 100,000 simultaneous connections."
            ),
            "normal_traffic_simulation": normal_1x,
            "burst_5x_simulation": burst_5x,
            "burst_10x_simulation": burst_10x,
        },
        "database_verification": {
            "expected_accepted_calls": expected_accepted,
            "persisted_calls": persisted_calls,
            "persisted_audits": persisted_audits,
            "distinct_call_ids": distinct_calls,
            "duplicate_count": persisted_calls - distinct_calls,
            "missing_audits": persisted_calls - persisted_audits,
            "invariant_check": db_integrity,
            "database_size_mb": round(db_size_bytes / (1024**2), 3),
            "estimated_http_plus_db_overhead_ms": db_overhead_ms,
        },
        "server_resources": {
            "peak_memory_mb": server_resources.peak_memory_mb,
            "average_memory_mb": server_resources.average_memory_mb,
            "cpu_percent_avg": server_resources.cpu_percent_avg,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run VoiceGuard Stage 6 end-to-end API benchmark.")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_OUTPUT_PATH)
    parser.add_argument("--single-count", type=int, default=1000)
    parser.add_argument("--batch-count", type=int, default=5000)
    args = parser.parse_args()

    records = (
        load_dataset_jsonl(args.dataset)
        if args.dataset.exists()
        else generate_synthetic_dataset(seed=42)
    )
    output = run_api_benchmark(
        records,
        single_valid_count=args.single_count,
        batch_valid_count=args.batch_count,
    )
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
