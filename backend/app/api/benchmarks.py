"""Read-only API endpoint serving generated Stage 6 benchmark summaries."""

import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, status

router = APIRouter(prefix="/benchmarks", tags=["Benchmarks"])

RESULTS_DIR = (
    Path(__file__).resolve().parent.parent.parent.parent / "benchmark" / "results"
)
DEFAULT_SUMMARY_PATH = RESULTS_DIR / "benchmark_summary.json"
DEFAULT_HYBRID_EVAL_PATH = RESULTS_DIR / "hybrid_evaluation_report.json"
EXPECTED_ARTIFACT_NAMES = (
    "benchmark_summary.json",
    "benchmark_results.csv",
    "detection_quality.json",
    "performance_report.md",
)


def get_benchmark_summary_path() -> Path:
    """Return path to the latest generated benchmark summary JSON."""
    return DEFAULT_SUMMARY_PATH


def get_hybrid_evaluation_path() -> Path:
    """Return path to the latest generated hybrid AI evaluation JSON."""
    return DEFAULT_HYBRID_EVAL_PATH


def get_artifact_availability(results_dir: Path | None = None) -> dict[str, bool]:
    """Check presence of generated benchmark artifact files without fabricating data."""
    target_dir = results_dir or get_benchmark_summary_path().parent
    return {
        name: (target_dir / name).is_file()
        for name in EXPECTED_ARTIFACT_NAMES
    }


@router.get(
    "/latest",
    summary="Get latest measured Stage 6 benchmark results",
)
def get_latest_benchmark() -> dict[str, Any]:
    """Return actual generated benchmark summary JSON, or a pending state if not yet run."""
    summary_path = get_benchmark_summary_path()
    artifacts = get_artifact_availability(summary_path.parent)

    if not summary_path.exists():
        return {
            "status": "pending",
            "message": "Benchmark results have not been generated yet. Run benchmark/run_all.py to generate measured results.",
            "artifacts": artifacts,
        }

    try:
        data = json.loads(summary_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to read benchmark summary: {exc}",
        ) from exc

    if not isinstance(data, dict):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Benchmark summary file has invalid JSON root structure.",
        )

    return {
        "status": "available",
        "artifacts": artifacts,
        **data,
    }


@router.get(
    "/hybrid",
    summary="Get deterministic vs LLM-only vs hybrid AI safety evaluation metrics",
)
def get_hybrid_evaluation() -> dict[str, Any]:
    """Return actual generated hybrid evaluation report, or pending state if absent."""
    report_path = get_hybrid_evaluation_path()
    if not report_path.exists():
        return {
            "status": "pending",
            "message": (
                "Hybrid AI evaluation report has not been generated yet. "
                "Run benchmark/evaluate_hybrid.py to generate measured comparisons."
            ),
        }

    try:
        data = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to read hybrid evaluation report: {exc}",
        ) from exc

    if not isinstance(data, dict):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Hybrid evaluation report has invalid JSON root structure.",
        )

    return {
        "status": "available",
        **data,
    }
