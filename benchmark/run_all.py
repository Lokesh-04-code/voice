"""Part 7: Orchestrator loading/generating dataset, running benchmarks, and writing reports."""

import argparse
import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from benchmark.benchmark_api import run_api_benchmark
from benchmark.benchmark_engine import run_engine_benchmark
from benchmark.generate_calls import (
    DEFAULT_OUTPUT_PATH,
    generate_synthetic_dataset,
    load_dataset_jsonl,
    write_dataset_jsonl,
)
from benchmark.metrics import collect_machine_specs

RESULTS_DIR = Path(__file__).resolve().parent / "results"


def _write_csv_summary(summary: dict[str, Any], path: Path) -> None:
    seq = summary["engine_benchmark"]["sequential"]
    conc = summary["engine_benchmark"]["concurrent"]
    api_single = summary["api_benchmark"]["single_call_api"]
    api_batch = summary["api_benchmark"]["batch_api"]
    normal_1x = summary["api_benchmark"]["daily_traffic_model"]["normal_traffic_simulation"]
    burst5 = summary["api_benchmark"]["daily_traffic_model"]["burst_5x_simulation"]
    burst10 = summary["api_benchmark"]["daily_traffic_model"]["burst_10x_simulation"]

    rows = [
        ("engine_sequential", summary["engine_benchmark"]["total_records"], seq["total_time_sec"], seq["throughput_calls_per_sec"], seq["latency"]["min_ms"], seq["latency"]["avg_ms"], seq["latency"]["p50_ms"], seq["latency"]["p95_ms"], seq["latency"]["p99_ms"], seq["latency"]["max_ms"], seq["resources"]["peak_memory_mb"], seq["resources"]["cpu_percent_avg"]),
        ("engine_concurrent", summary["engine_benchmark"]["total_records"], conc["total_time_sec"], conc["throughput_calls_per_sec"], conc["latency"]["min_ms"], conc["latency"]["avg_ms"], conc["latency"]["p50_ms"], conc["latency"]["p95_ms"], conc["latency"]["p99_ms"], conc["latency"]["max_ms"], conc["resources"]["peak_memory_mb"], conc["resources"]["cpu_percent_avg"]),
        ("api_single_c4", api_single["submitted"], api_single["total_time_sec"], api_single["throughput_calls_per_sec"], api_single["latency"]["min_ms"], api_single["latency"]["avg_ms"], api_single["latency"]["p50_ms"], api_single["latency"]["p95_ms"], api_single["latency"]["p99_ms"], api_single["latency"]["max_ms"], summary["api_benchmark"]["server_resources"]["peak_memory_mb"], summary["api_benchmark"]["server_resources"]["cpu_percent_avg"]),
        ("api_batch_500_c4", api_batch["calls_created"], api_batch["total_time_sec"], api_batch["throughput_calls_per_sec"], api_batch["batch_http_latency"]["min_ms"], api_batch["batch_http_latency"]["avg_ms"], api_batch["batch_http_latency"]["p50_ms"], api_batch["batch_http_latency"]["p95_ms"], api_batch["batch_http_latency"]["p99_ms"], api_batch["batch_http_latency"]["max_ms"], summary["api_benchmark"]["server_resources"]["peak_memory_mb"], summary["api_benchmark"]["server_resources"]["cpu_percent_avg"]),
        ("traffic_normal_1x", normal_1x["submitted"], normal_1x["total_time_sec"], normal_1x["throughput_calls_per_sec"], normal_1x["latency"]["min_ms"], normal_1x["latency"]["avg_ms"], normal_1x["latency"]["p50_ms"], normal_1x["latency"]["p95_ms"], normal_1x["latency"]["p99_ms"], normal_1x["latency"]["max_ms"], summary["api_benchmark"]["server_resources"]["peak_memory_mb"], summary["api_benchmark"]["server_resources"]["cpu_percent_avg"]),
        ("traffic_burst_5x", burst5["submitted"], burst5["total_time_sec"], burst5["throughput_calls_per_sec"], burst5["latency"]["min_ms"], burst5["latency"]["avg_ms"], burst5["latency"]["p50_ms"], burst5["latency"]["p95_ms"], burst5["latency"]["p99_ms"], burst5["latency"]["max_ms"], summary["api_benchmark"]["server_resources"]["peak_memory_mb"], summary["api_benchmark"]["server_resources"]["cpu_percent_avg"]),
        ("traffic_burst_10x", burst10["submitted"], burst10["total_time_sec"], burst10["throughput_calls_per_sec"], burst10["latency"]["min_ms"], burst10["latency"]["avg_ms"], burst10["latency"]["p50_ms"], burst10["latency"]["p95_ms"], burst10["latency"]["p99_ms"], burst10["latency"]["max_ms"], summary["api_benchmark"]["server_resources"]["peak_memory_mb"], summary["api_benchmark"]["server_resources"]["cpu_percent_avg"]),
    ]

    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            [
                "benchmark_phase",
                "records_processed",
                "total_time_sec",
                "throughput_calls_per_sec",
                "min_ms",
                "avg_ms",
                "p50_ms",
                "p95_ms",
                "p99_ms",
                "max_ms",
                "peak_memory_mb",
                "cpu_percent_avg",
            ]
        )
        writer.writerows(rows)


def _write_markdown_report(summary: dict[str, Any], path: Path) -> None:
    specs = summary["machine_specs"]
    seq = summary["engine_benchmark"]["sequential"]
    conc = summary["engine_benchmark"]["concurrent"]
    api_s = summary["api_benchmark"]["single_call_api"]
    api_b = summary["api_benchmark"]["batch_api"]
    dup_p = summary["api_benchmark"]["duplicate_prevention_probe"]
    db_v = summary["api_benchmark"]["database_verification"]
    qual = summary["detection_quality"]["overall"]
    grouped = summary["detection_quality"]["grouped_evaluation"]

    grouped_rows = "\n".join(
        f"| {grp} | {m['true_positives']} | {m['false_positives']} | {m['false_negatives']} | {m['precision']} | {m['recall']} | {m['f1_score']} |"
        for grp, m in grouped.items()
    )

    md = f"""# VoiceGuard AI — Stage 6 Performance Benchmark Report

Generated at: `{summary['generated_at']}`

> **Disclaimer:** Detection quality metrics are measured strictly against synthetic ground-truth labels (`seed=42`) and are not equivalent to real-world production accuracy.

## 1. Machine Specifications & Software Versions
- **OS:** {specs['os']}
- **CPU:** {specs['processor']} ({specs['physical_cpus']} physical / {specs['logical_cpus']} logical cores)
- **RAM:** {specs['total_ram_gb']} GB
- **Python:** {specs['python_version']} | **FastAPI:** {specs['fastapi_version']} | **Pydantic:** {specs['pydantic_version']} | **SQLAlchemy:** {specs['sqlalchemy_version']}

## 2. Synthetic Dataset Distribution (N = {summary['dataset']['total_records']:,}, seed = {summary['dataset']['seed']})
{chr(10).join(f"- **{k}**: {v:,}" for k, v in summary['dataset']['distribution'].items())}

## 3. Standalone Detection Engine ({summary['engine_benchmark']['total_records']:,} Records)
| Mode | Time (s) | Throughput (calls/s) | Avg (ms) | P50 (ms) | P95 (ms) | P99 (ms) | Peak Mem (MB) | CPU (%) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Sequential | {seq['total_time_sec']} | {seq['throughput_calls_per_sec']} | {seq['latency']['avg_ms']} | {seq['latency']['p50_ms']} | {seq['latency']['p95_ms']} | {seq['latency']['p99_ms']} | {seq['resources']['peak_memory_mb']} | {seq['resources']['cpu_percent_avg']} |
| Concurrent ({conc['workers']}w) | {conc['total_time_sec']} | {conc['throughput_calls_per_sec']} | {conc['latency']['avg_ms']} | {conc['latency']['p50_ms']} | {conc['latency']['p95_ms']} | {conc['latency']['p99_ms']} | {conc['resources']['peak_memory_mb']} | {conc['resources']['cpu_percent_avg']} |

- Concurrent consistency mismatches: **{conc['consistency_mismatches']}**

## 4. End-to-End HTTP API + Isolated SQLite Benchmark
- **Single-Call (`POST /api/v1/calls/audit`, c={api_s['workers']})**: {api_s['successful_requests']} succeeded, {api_s['failed_requests']} failed (expected malformed rejections), throughput **{api_s['throughput_calls_per_sec']} calls/s**, avg **{api_s['latency']['avg_ms']} ms**, P95 **{api_s['latency']['p95_ms']} ms**, P99 **{api_s['latency']['p99_ms']} ms**.
- **Duplicate Prevention Probe**: {dup_p['submitted']} duplicate calls submitted -> **{dup_p['rejected_409']}** rejected (`409 Conflict`), **{dup_p['unexpected_created']}** created.
- **Batch (`POST /api/v1/calls/batch`, 500/batch, c={api_b['workers']})**: {api_b['calls_created']} calls ingested in **{api_b['total_time_sec']} s** (**{api_b['throughput_calls_per_sec']} calls/s**).
- **Database Verification**: {db_v['persisted_calls']} calls, {db_v['persisted_audits']} audits, {db_v['duplicate_count']} duplicates, {db_v['missing_audits']} missing audits, DB size **{db_v['database_size_mb']} MB**, invariant check passed = **{db_v['invariant_check']['passed']}**.

## 5. Detection Quality ({summary['detection_quality']['valid_calls_evaluated']:,} Valid Synthetic Records)
- **Overall:** TP={qual['true_positives']}, FP={qual['false_positives']}, TN={qual['true_negatives']}, FN={qual['false_negatives']} | **Precision={qual['precision']}**, **Recall={qual['recall']}**, **F1={qual['f1_score']}**

| Group | TP | FP | FN | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|
{grouped_rows}
"""
    path.write_text(md, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Stage 6 VoiceGuard benchmarks.")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_OUTPUT_PATH)
    parser.add_argument("--limit", type=int, default=0, help="Optional subset size (e.g. 1000 for smoke run).")
    parser.add_argument("--single-count", type=int, default=1000)
    parser.add_argument("--batch-count", type=int, default=5000)
    parser.add_argument("--skip-write-reports", action="store_true")
    args = parser.parse_args()

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    seed = 42
    if args.dataset.exists():
        records = load_dataset_jsonl(args.dataset)
    else:
        records = generate_synthetic_dataset(seed=seed)
        write_dataset_jsonl(records, output_path=args.dataset)

    if args.limit and args.limit > 0:
        records = records[: args.limit]

    distribution = dict(Counter(r["category_label"] for r in records))
    specs = collect_machine_specs()
    engine_res = run_engine_benchmark(records)
    api_res = run_api_benchmark(
        records,
        single_valid_count=min(args.single_count, len(records)),
        single_malformed_count=min(40, sum(1 for r in records if r["is_malformed"])),
        batch_valid_count=min(args.batch_count, sum(1 for r in records if not r["is_malformed"])),
        engine_avg_ms=engine_res["sequential"]["latency"]["avg_ms"],
    )

    detection_quality_payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "machine_specs": specs,
        **engine_res["detection_quality"],
    }

    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "machine_specs": specs,
        "dataset": {
            "path": str(args.dataset),
            "seed": seed,
            "total_records": len(records),
            "distribution": distribution,
        },
        "engine_benchmark": {
            k: v for k, v in engine_res.items() if k != "detection_quality"
        },
        "api_benchmark": api_res,
        "detection_quality": engine_res["detection_quality"],
    }

    if not args.skip_write_reports:
        (RESULTS_DIR / "benchmark_summary.json").write_text(
            json.dumps(summary, indent=2),
            encoding="utf-8",
        )
        (RESULTS_DIR / "detection_quality.json").write_text(
            json.dumps(detection_quality_payload, indent=2),
            encoding="utf-8",
        )
        _write_csv_summary(summary, RESULTS_DIR / "benchmark_results.csv")
        _write_markdown_report(summary, RESULTS_DIR / "performance_report.md")
        print(f"Benchmark suite complete ({len(records)} records). Artifacts written to {RESULTS_DIR}")
    else:
        print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
