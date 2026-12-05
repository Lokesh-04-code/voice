"""Shared latency, classification, and resource monitoring utilities for benchmarks."""

import math
import os
import platform
import threading
import time
from dataclasses import dataclass
from typing import Any

import fastapi
import psutil
import pydantic
import sqlalchemy


def compute_percentile(sorted_values: list[float], percentile: float) -> float:
    """Compute linear-interpolated percentile on a pre-sorted non-empty list."""
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return round(sorted_values[0], 4)

    rank = (percentile / 100.0) * (len(sorted_values) - 1)
    lower_idx = int(math.floor(rank))
    upper_idx = int(math.ceil(rank))
    if lower_idx == upper_idx:
        return round(sorted_values[lower_idx], 4)
    weight = rank - lower_idx
    value = sorted_values[lower_idx] * (1.0 - weight) + sorted_values[upper_idx] * weight
    return round(value, 4)


def compute_latency_stats(latencies_ms: list[float]) -> dict[str, float]:
    """Compute min, avg, p50, p95, p99, and max latency in milliseconds."""
    if not latencies_ms:
        return {
            "min_ms": 0.0,
            "avg_ms": 0.0,
            "p50_ms": 0.0,
            "p95_ms": 0.0,
            "p99_ms": 0.0,
            "max_ms": 0.0,
        }
    ordered = sorted(latencies_ms)
    return {
        "min_ms": round(ordered[0], 4),
        "avg_ms": round(sum(ordered) / len(ordered), 4),
        "p50_ms": compute_percentile(ordered, 50.0),
        "p95_ms": compute_percentile(ordered, 95.0),
        "p99_ms": compute_percentile(ordered, 99.0),
        "max_ms": round(ordered[-1], 4),
    }


def compute_classification_metrics(
    tp: int,
    fp: int,
    tn: int,
    fn: int,
) -> dict[str, float | int]:
    """Compute precision, recall, F1-score, FPR, and FNR with zero-division guards."""
    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (
        (2.0 * precision * recall) / (precision + recall)
        if (precision + recall) > 0
        else 0.0
    )
    fpr = fp / (fp + tn) if (fp + tn) > 0 else 0.0
    fnr = fn / (fn + tp) if (fn + tp) > 0 else 0.0
    return {
        "true_positives": tp,
        "false_positives": fp,
        "true_negatives": tn,
        "false_negatives": fn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1_score": round(f1, 4),
        "false_positive_rate": round(fpr, 4),
        "false_negative_rate": round(fnr, 4),
    }


def collect_machine_specs() -> dict[str, Any]:
    """Collect local hardware and software version metadata."""
    vm = psutil.virtual_memory()
    freq = psutil.cpu_freq()
    return {
        "os": platform.platform(),
        "architecture": platform.machine(),
        "processor": platform.processor() or "unknown",
        "logical_cpus": os.cpu_count() or 1,
        "physical_cpus": psutil.cpu_count(logical=False) or 1,
        "cpu_max_mhz": round(freq.max, 1) if freq else None,
        "total_ram_gb": round(vm.total / (1024**3), 2),
        "python_version": platform.python_version(),
        "fastapi_version": fastapi.__version__,
        "pydantic_version": pydantic.__version__,
        "sqlalchemy_version": sqlalchemy.__version__,
    }


@dataclass(frozen=True)
class ResourceSnapshot:
    """Aggregated process CPU and memory measurements."""

    peak_memory_mb: float
    average_memory_mb: float
    cpu_percent_avg: float


class ResourceMonitor:
    """Background sampler measuring process-tree RSS memory and CPU utilization."""

    def __init__(self, pid: int | None = None, interval_sec: float = 0.05) -> None:
        self._root_pid = pid or os.getpid()
        self._logical_cpus = os.cpu_count() or 1
        self._interval = interval_sec
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._tracked: dict[int, psutil.Process] = {}
        self._mem_samples_mb: list[float] = []
        self._cpu_samples: list[float] = []

    def _refresh_tree(self) -> list[psutil.Process]:
        try:
            root = self._tracked.get(self._root_pid) or psutil.Process(self._root_pid)
            self._tracked[self._root_pid] = root
            procs = [root]
            for child in root.children(recursive=True):
                if child.pid not in self._tracked:
                    try:
                        child.cpu_percent(interval=None)
                    except psutil.Error:
                        continue
                    self._tracked[child.pid] = child
                procs.append(self._tracked[child.pid])
            return procs
        except psutil.Error:
            return []

    def _collect_sample(self) -> None:
        procs = self._refresh_tree()
        if not procs:
            return
        total_rss = 0.0
        total_cpu = 0.0
        for p in procs:
            try:
                total_rss += p.memory_info().rss / (1024**2)
                total_cpu += p.cpu_percent(interval=None)
            except psutil.Error:
                continue
        if total_rss > 0.0:
            self._mem_samples_mb.append(total_rss)
        if total_cpu > 0.0:
            self._cpu_samples.append(min(100.0, total_cpu / self._logical_cpus))

    def _sample_loop(self) -> None:
        while not self._stop_event.is_set():
            self._collect_sample()
            self._stop_event.wait(self._interval)

    def __enter__(self) -> "ResourceMonitor":
        self._tracked = {}
        self._mem_samples_mb = []
        self._cpu_samples = []
        for p in self._refresh_tree():
            try:
                p.cpu_percent(interval=None)
                self._mem_samples_mb.append(p.memory_info().rss / (1024**2))
            except psutil.Error:
                pass
        if self._mem_samples_mb:
            self._mem_samples_mb = [sum(self._mem_samples_mb)]
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._sample_loop, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *_args: Any) -> None:
        self._collect_sample()
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)

    def snapshot(self) -> ResourceSnapshot:
        """Return peak/average memory (MB) and normalized average CPU % observed."""
        if not self._mem_samples_mb:
            return ResourceSnapshot(0.0, 0.0, 0.0)
        return ResourceSnapshot(
            peak_memory_mb=round(max(self._mem_samples_mb), 2),
            average_memory_mb=round(sum(self._mem_samples_mb) / len(self._mem_samples_mb), 2),
            cpu_percent_avg=round(
                sum(self._cpu_samples) / len(self._cpu_samples), 2
            )
            if self._cpu_samples
            else 0.0,
        )
