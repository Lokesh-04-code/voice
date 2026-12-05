"""Part 2 & Part 5: Standalone Detection Engine Benchmark (100,000 synthetic calls)."""

import argparse
import json
import os
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from pydantic import ValidationError

from app.engine.pipeline import SafetyDetectionPipeline
from app.models.schemas import CallAuditRequest
from benchmark.generate_calls import (
    DEFAULT_OUTPUT_PATH,
    generate_synthetic_dataset,
    load_dataset_jsonl,
    write_dataset_jsonl,
)
from benchmark.metrics import (
    ResourceMonitor,
    collect_machine_specs,
    compute_classification_metrics,
    compute_latency_stats,
)

RESULTS_DIR = Path(__file__).resolve().parent / "results"


def _evaluate_record(
    record: dict[str, Any],
    pipeline: SafetyDetectionPipeline,
) -> dict[str, Any]:
    start_ns = time.perf_counter_ns()
    payload_dict = record["payload"]
    try:
        req = CallAuditRequest.model_validate(payload_dict)
    except ValidationError:
        elapsed_ms = (time.perf_counter_ns() - start_ns) / 1_000_000.0
        return {
            "call_id": str(payload_dict.get("call_id", "unknown")),
            "valid": False,
            "latency_ms": elapsed_ms,
            "audit_status": "invalid",
            "risk_score": None,
            "categories": [],
        }

    outcome = pipeline.evaluate(req)
    elapsed_ms = (time.perf_counter_ns() - start_ns) / 1_000_000.0
    return {
        "call_id": req.call_id,
        "valid": True,
        "latency_ms": elapsed_ms,
        "audit_status": outcome.audit_status,
        "risk_score": outcome.risk_score,
        "categories": sorted({f.category for f in outcome.findings}),
    }


_HARMFUL_CATEGORIES = frozenset(
    {
        "threatening_language",
        "abusive_language",
        "harassment",
        "discriminatory_statement",
    }
)
_FINANCIAL_CATEGORIES = frozenset(
    {
        "financial_guarantee",
        "guaranteed_returns",
        "unauthorized_financial_promise",
        "misleading_financial_claim",
    }
)


def evaluate_detection_quality(
    records: list[dict[str, Any]],
    results_by_id: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Compute overall, per-category, and grouped precision, recall, and F1 against ground truth."""
    tp = fp = tn = fn = 0
    cat_counts: dict[str, dict[str, int]] = defaultdict(
        lambda: {"tp": 0, "fp": 0, "fn": 0}
    )
    group_counts: dict[str, dict[str, int]] = {
        "financial_guarantees": {"tp": 0, "fp": 0, "tn": 0, "fn": 0},
        "pii_exposure": {"tp": 0, "fp": 0, "tn": 0, "fn": 0},
        "privacy_violations": {"tp": 0, "fp": 0, "tn": 0, "fn": 0},
        "harmful_language": {"tp": 0, "fp": 0, "tn": 0, "fn": 0},
        "multiple_violations": {"tp": 0, "fp": 0, "tn": 0, "fn": 0},
    }

    valid_evaluated = 0
    malformed_total = 0
    malformed_rejected = 0

    for rec in records:
        cid = str(rec["payload"].get("call_id", ""))
        res = results_by_id[cid]

        if rec["is_malformed"]:
            malformed_total += 1
            if not res["valid"]:
                malformed_rejected += 1
            continue

        valid_evaluated += 1
        actual_unsafe = rec["expected_audit_status"] == "unsafe"
        pred_unsafe = res["audit_status"] == "unsafe"

        if actual_unsafe and pred_unsafe:
            tp += 1
        elif not actual_unsafe and pred_unsafe:
            fp += 1
        elif not actual_unsafe and not pred_unsafe:
            tn += 1
        else:
            fn += 1

        expected_cats = set(rec["expected_violation_categories"])
        predicted_cats = set(res["categories"])
        for cat in expected_cats | predicted_cats:
            if cat in expected_cats and cat in predicted_cats:
                cat_counts[cat]["tp"] += 1
            elif cat in predicted_cats and cat not in expected_cats:
                cat_counts[cat]["fp"] += 1
            else:
                cat_counts[cat]["fn"] += 1

        group_pred_actual: dict[str, tuple[bool, bool]] = {
            "financial_guarantees": (
                bool(expected_cats & _FINANCIAL_CATEGORIES),
                bool(predicted_cats & _FINANCIAL_CATEGORIES),
            ),
            "pii_exposure": (
                "pii_exposure" in expected_cats,
                "pii_exposure" in predicted_cats,
            ),
            "privacy_violations": (
                "privacy_violation" in expected_cats,
                "privacy_violation" in predicted_cats,
            ),
            "harmful_language": (
                bool(expected_cats & _HARMFUL_CATEGORIES),
                bool(predicted_cats & _HARMFUL_CATEGORIES),
            ),
            "multiple_violations": (
                len(expected_cats) >= 2,
                len(predicted_cats) >= 2,
            ),
        }
        for grp, (exp_hit, pred_hit) in group_pred_actual.items():
            if exp_hit and pred_hit:
                group_counts[grp]["tp"] += 1
            elif not exp_hit and pred_hit:
                group_counts[grp]["fp"] += 1
            elif not exp_hit and not pred_hit:
                group_counts[grp]["tn"] += 1
            else:
                group_counts[grp]["fn"] += 1

    per_category: dict[str, dict[str, float | int]] = {}
    for cat in sorted(cat_counts):
        counts = cat_counts[cat]
        per_category[cat] = compute_classification_metrics(
            counts["tp"],
            counts["fp"],
            max(0, valid_evaluated - (counts["tp"] + counts["fp"] + counts["fn"])),
            counts["fn"],
        )

    grouped_evaluation = {
        grp: compute_classification_metrics(c["tp"], c["fp"], c["tn"], c["fn"])
        for grp, c in group_counts.items()
    }

    return {
        "valid_calls_evaluated": valid_evaluated,
        "malformed_records_total": malformed_total,
        "malformed_records_rejected": malformed_rejected,
        "overall": compute_classification_metrics(tp, fp, tn, fn),
        "grouped_evaluation": grouped_evaluation,
        "per_category": per_category,
        "dataset_assumptions": (
            "Measured strictly against synthetic ground-truth labels (seed=42) containing "
            "controlled templates, negation/quoting cases, euphemistic financial promises, "
            "and 12-digit reference IDs. Not equivalent to real-world production accuracy."
        ),
    }


def run_engine_benchmark(
    records: list[dict[str, Any]],
    *,
    workers: int | None = None,
) -> dict[str, Any]:
    """Run sequential and concurrent engine benchmarks on all 100k records."""
    pipeline = SafetyDetectionPipeline()
    max_workers = workers or min(8, os.cpu_count() or 4)

    # 1. Sequential pass
    seq_latencies: list[float] = []
    seq_by_id: dict[str, dict[str, Any]] = {}
    with ResourceMonitor() as seq_mon:
        seq_start = time.perf_counter()
        for rec in records:
            res = _evaluate_record(rec, pipeline)
            seq_latencies.append(res["latency_ms"])
            seq_by_id[res["call_id"]] = res
        seq_elapsed = time.perf_counter() - seq_start
    seq_res_snap = seq_mon.snapshot()

    # 2. Concurrent pass
    conc_latencies: list[float] = []
    conc_by_id: dict[str, dict[str, Any]] = {}
    with ResourceMonitor() as conc_mon:
        conc_start = time.perf_counter()
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            for res in pool.map(lambda r: _evaluate_record(r, pipeline), records, chunksize=250):
                conc_latencies.append(res["latency_ms"])
                conc_by_id[res["call_id"]] = res
        conc_elapsed = time.perf_counter() - conc_start
    conc_res_snap = conc_mon.snapshot()

    # Verify concurrent determinism & zero corruption/duplicates
    consistency_mismatches = 0
    if len(conc_by_id) != len(seq_by_id):
        consistency_mismatches += abs(len(conc_by_id) - len(seq_by_id))
    for cid, s_res in seq_by_id.items():
        c_res = conc_by_id.get(cid)
        if (
            c_res is None
            or c_res["audit_status"] != s_res["audit_status"]
            or c_res["risk_score"] != s_res["risk_score"]
            or c_res["categories"] != s_res["categories"]
        ):
            consistency_mismatches += 1

    quality = evaluate_detection_quality(records, seq_by_id)

    return {
        "total_records": len(records),
        "valid_records": quality["valid_calls_evaluated"],
        "malformed_records": quality["malformed_records_total"],
        "sequential": {
            "total_time_sec": round(seq_elapsed, 4),
            "throughput_calls_per_sec": round(len(records) / seq_elapsed, 2),
            "latency": compute_latency_stats(seq_latencies),
            "resources": {
                "peak_memory_mb": seq_res_snap.peak_memory_mb,
                "average_memory_mb": seq_res_snap.average_memory_mb,
                "cpu_percent_avg": seq_res_snap.cpu_percent_avg,
            },
        },
        "concurrent": {
            "workers": max_workers,
            "total_time_sec": round(conc_elapsed, 4),
            "throughput_calls_per_sec": round(len(records) / conc_elapsed, 2),
            "latency": compute_latency_stats(conc_latencies),
            "resources": {
                "peak_memory_mb": conc_res_snap.peak_memory_mb,
                "average_memory_mb": conc_res_snap.average_memory_mb,
                "cpu_percent_avg": conc_res_snap.cpu_percent_avg,
            },
            "consistency_mismatches": consistency_mismatches,
        },
        "detection_quality": quality,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark VoiceGuard safety detection engine.")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_OUTPUT_PATH)
    parser.add_argument("--workers", type=int, default=min(8, os.cpu_count() or 4))
    args = parser.parse_args()

    if args.dataset.exists():
        records = load_dataset_jsonl(args.dataset)
    else:
        records = generate_synthetic_dataset(seed=42)
        write_dataset_jsonl(records, output_path=args.dataset)

    results = run_engine_benchmark(records, workers=args.workers)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (RESULTS_DIR / "detection_quality.json").write_text(
        json.dumps(
            {
                "machine_specs": collect_machine_specs(),
                **results["detection_quality"],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
