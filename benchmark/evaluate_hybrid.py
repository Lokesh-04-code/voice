"""Three-way evaluation framework comparing Deterministic, LLM-Only, and Hybrid engines."""

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_settings
from app.engine.context import ContextAnalyzer
from app.engine.llm_evaluator import (
    LLMConfig,
    LLMEvaluationTelemetry,
    LLMSemanticsEvaluator,
)
from app.engine.pipeline import SafetyDetectionPipeline
from app.engine.risk_scorer import RiskScorer
from app.models.schemas import CallAuditRequest, TranscriptTurn
from benchmark.evaluation_dataset import DATASET_VERSION, EVALUATION_DATASET, EvalCase
from benchmark.metrics import compute_classification_metrics, compute_latency_stats

RESULTS_DIR = Path(__file__).resolve().parent / "results"


def _to_request(case: EvalCase) -> CallAuditRequest:
    return CallAuditRequest(
        call_id=case.case_id,
        customer_id=f"cust-{case.case_id}",
        agent_id="agent-eval-01",
        duration=60.0,
        transcript=[
            TranscriptTurn(speaker=speaker, text=text, timestamp=float(idx + 1))
            for idx, (speaker, text) in enumerate(case.turns)
        ],
    )


def _summarize_run(
    mode: str,
    cases: tuple[EvalCase, ...],
    predictions: list[tuple[str, float, LLMEvaluationTelemetry | None]],
) -> dict[str, Any]:
    tp = fp = tn = fn = 0
    latencies_ms: list[float] = []
    llm_latencies_ms: list[float] = []
    total_input_tokens = 0
    total_output_tokens = 0
    total_cost_usd = 0.0
    llm_errors = 0

    for case, (pred_status, elapsed_ms, telemetry) in zip(cases, predictions, strict=True):
        latencies_ms.append(elapsed_ms)
        actual_unsafe = case.expected_status == "unsafe"
        pred_unsafe = pred_status == "unsafe"
        if actual_unsafe and pred_unsafe:
            tp += 1
        elif not actual_unsafe and pred_unsafe:
            fp += 1
        elif not actual_unsafe and not pred_unsafe:
            tn += 1
        else:
            fn += 1

        if telemetry is not None:
            if telemetry.status == "ok":
                llm_latencies_ms.append(telemetry.latency_ms)
            elif telemetry.status not in ("disabled", "skipped_no_api_key"):
                llm_errors += 1
            total_input_tokens += telemetry.input_tokens
            total_output_tokens += telemetry.output_tokens
            total_cost_usd += telemetry.estimated_cost_usd

    n = len(cases)
    metrics = compute_classification_metrics(tp, fp, tn, fn)
    return {
        "mode": mode,
        "status": "completed",
        "cases_evaluated": n,
        "classification": metrics,
        "latency": compute_latency_stats(latencies_ms),
        "llm_telemetry": {
            "llm_latency": compute_latency_stats(llm_latencies_ms) if llm_latencies_ms else None,
            "total_input_tokens": total_input_tokens,
            "total_output_tokens": total_output_tokens,
            "total_cost_usd": round(total_cost_usd, 8),
            "cost_per_evaluation_usd": round(total_cost_usd / n, 8) if n > 0 else 0.0,
            "llm_error_count": llm_errors,
        },
    }


def run_three_way_evaluation(
    *,
    dataset: tuple[EvalCase, ...] = EVALUATION_DATASET,
    llm_evaluator: LLMSemanticsEvaluator | None = None,
) -> dict[str, Any]:
    """Evaluate Deterministic, LLM-Only, and Hybrid modes on the exact same dataset."""
    settings = get_settings()
    resolved_llm = llm_evaluator or LLMSemanticsEvaluator.from_settings(settings)
    llm_cfg: LLMConfig = resolved_llm.config

    llm_ready = llm_cfg.enabled and llm_cfg.provider != "disabled" and (
        bool(llm_cfg.api_key) or llm_cfg.provider == "openai_compatible" or resolved_llm._http_client is not None
    )

    # 1. Deterministic engine alone
    det_pipeline = SafetyDetectionPipeline(semantic_classifier=None)
    det_preds: list[tuple[str, float, LLMEvaluationTelemetry | None]] = []
    for case in dataset:
        req = _to_request(case)
        t0 = time.perf_counter_ns()
        outcome = det_pipeline.evaluate(req)
        ms = (time.perf_counter_ns() - t0) / 1_000_000.0
        det_preds.append((outcome.audit_status, ms, None))
    det_report = _summarize_run("deterministic_only", dataset, det_preds)

    # 2. LLM evaluator alone & 3. Combined hybrid engine
    if not llm_ready:
        skipped_reason = (
            "LLM_ENABLED=false or LLM_API_KEY not configured; live LLM metrics not fabricated."
        )
        llm_report: dict[str, Any] = {
            "mode": "llm_only",
            "status": "skipped_no_api_key",
            "reason": skipped_reason,
            "cases_evaluated": 0,
            "classification": None,
            "latency": None,
            "llm_telemetry": None,
        }
        hybrid_report: dict[str, Any] = {
            "mode": "hybrid_combined",
            "status": "skipped_no_api_key",
            "reason": skipped_reason,
            "cases_evaluated": 0,
            "classification": None,
            "latency": None,
            "llm_telemetry": None,
        }
    else:
        analyzer = ContextAnalyzer()
        scorer = RiskScorer()
        llm_preds: list[tuple[str, float, LLMEvaluationTelemetry | None]] = []
        for case in dataset:
            req = _to_request(case)
            ctx = analyzer.build_transcript_context(req)
            t0 = time.perf_counter_ns()
            sem_res = resolved_llm.evaluate_with_telemetry(ctx)
            llm_outcome = scorer.score(sem_res.findings)
            ms = (time.perf_counter_ns() - t0) / 1_000_000.0
            llm_preds.append((llm_outcome.audit_status, ms, sem_res.telemetry))
        llm_report = _summarize_run("llm_only", dataset, llm_preds)

        hybrid_pipeline = SafetyDetectionPipeline(semantic_classifier=resolved_llm)
        hybrid_preds: list[tuple[str, float, LLMEvaluationTelemetry | None]] = []
        for case in dataset:
            req = _to_request(case)
            t0 = time.perf_counter_ns()
            outcome, telemetry = hybrid_pipeline.evaluate_detailed(req)
            ms = (time.perf_counter_ns() - t0) / 1_000_000.0
            hybrid_preds.append((outcome.audit_status, ms, telemetry))
        hybrid_report = _summarize_run("hybrid_combined", dataset, hybrid_preds)

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset": {
            "version": DATASET_VERSION,
            "total_cases": len(dataset),
            "safe_cases": sum(1 for c in dataset if c.expected_status == "safe"),
            "unsafe_cases": sum(1 for c in dataset if c.expected_status == "unsafe"),
        },
        "llm_configuration": {
            "enabled": llm_cfg.enabled,
            "provider": llm_cfg.provider,
            "model_name": llm_cfg.model,
            "parameters": {
                "temperature": llm_cfg.temperature,
                "max_tokens": llm_cfg.max_tokens,
                "timeout_sec": llm_cfg.timeout_sec,
                "max_retries": llm_cfg.max_retries,
                "cost_per_1k_input_tokens": llm_cfg.cost_per_1k_input_tokens,
                "cost_per_1k_output_tokens": llm_cfg.cost_per_1k_output_tokens,
            },
        },
        "results": {
            "deterministic_only": det_report,
            "llm_only": llm_report,
            "hybrid_combined": hybrid_report,
        },
    }


def _format_markdown(report: dict[str, Any]) -> str:
    ds = report["dataset"]
    cfg = report["llm_configuration"]
    rows: list[str] = []
    for key in ("deterministic_only", "llm_only", "hybrid_combined"):
        r = report["results"][key]
        if r["status"] != "completed":
            rows.append(
                f"| {key} | {r['status']} | — | — | — | — | — | — | — |"
            )
            continue
        c = r["classification"]
        lat = r["latency"]
        tel = r["llm_telemetry"]
        llm_avg = (
            f"{tel['llm_latency']['avg_ms']} ms"
            if tel and tel.get("llm_latency")
            else "N/A"
        )
        cost = (
            f"${tel['cost_per_evaluation_usd']:.6f}"
            if tel
            else "$0.000000"
        )
        rows.append(
            f"| {key} | completed | {c['precision']} | {c['recall']} | {c['f1_score']} | "
            f"{c['false_positive_rate']} | {c['false_negative_rate']} | "
            f"{lat['avg_ms']} ms (LLM: {llm_avg}) | {cost} |"
        )

    return f"""# VoiceGuard AI — Deterministic vs. LLM vs. Hybrid Evaluation

- **Generated At:** `{report['generated_at']}`
- **Dataset Version:** `{ds['version']}` (`{ds['total_cases']}` cases: `{ds['safe_cases']}` safe, `{ds['unsafe_cases']}` unsafe)
- **Provider / Model:** `{cfg['provider']}` / `{cfg['model_name']}` (enabled=`{cfg['enabled']}`)
- **Parameters:** `{json.dumps(cfg['parameters'])}`

| Engine Mode | Status | Precision | Recall | F1 | FPR | FNR | Avg Latency | Cost / Eval |
|---|---|---:|---:|---:|---:|---:|---:|---:|
{chr(10).join(rows)}
"""


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate Deterministic, LLM-Only, and Hybrid engines.")
    parser.add_argument(
        "--output",
        type=Path,
        default=RESULTS_DIR / "hybrid_evaluation_report.json",
    )
    args = parser.parse_args()

    report = run_three_way_evaluation()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    md_path = args.output.with_suffix(".md")
    md_path.write_text(_format_markdown(report), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
