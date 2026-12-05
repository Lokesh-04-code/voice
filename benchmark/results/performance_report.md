# VoiceGuard AI — Stage 6 Performance Benchmark Report

Generated at: `2026-12-04T22:56:07.361287+00:00`

> **Disclaimer:** Detection quality metrics are measured strictly against synthetic ground-truth labels (`seed=42`) and are not equivalent to real-world production accuracy.

## 1. Machine Specifications & Software Versions
- **OS:** Windows-11-10.0.26300-SP0
- **CPU:** Intel64 Family 6 Model 140 Stepping 2, GenuineIntel (4 physical / 8 logical cores)
- **RAM:** 7.74 GB
- **Python:** 3.13.14 | **FastAPI:** 0.128.8 | **Pydantic:** 2.14.4 | **SQLAlchemy:** 2.1.9

## 2. Synthetic Dataset Distribution (N = 100,000, seed = 42)
- **normal_safe**: 62,000
- **malformed**: 2,000
- **harmful_language**: 4,000
- **financial_guarantee**: 6,000
- **adversarial**: 3,000
- **privacy_violation**: 5,000
- **contextual_false_positives**: 4,500
- **negated_statements**: 4,500
- **pii_exposure**: 5,000
- **multiple_violations**: 4,000

## 3. Standalone Detection Engine (100,000 Records)
| Mode | Time (s) | Throughput (calls/s) | Avg (ms) | P50 (ms) | P95 (ms) | P99 (ms) | Peak Mem (MB) | CPU (%) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Sequential | 140.2793 | 712.86 | 1.3756 | 0.6363 | 2.2937 | 15.0277 | 348.25 | 11.04 |
| Concurrent (8w) | 123.0129 | 812.92 | 9.3567 | 0.7179 | 4.9361 | 261.2761 | 511.27 | 11.19 |

- Concurrent consistency mismatches: **0**

## 4. End-to-End HTTP API + Isolated SQLite Benchmark
- **Single-Call (`POST /api/v1/calls/audit`, c=4)**: 1000 succeeded, 40 failed (expected malformed rejections), throughput **8.71 calls/s**, avg **404.1607 ms**, P95 **996.1315 ms**, P99 **2104.6168 ms**.
- **Duplicate Prevention Probe**: 50 duplicate calls submitted -> **50** rejected (`409 Conflict`), **0** created.
- **Batch (`POST /api/v1/calls/batch`, 500/batch, c=2)**: 5000 calls ingested in **20.3745 s** (**245.41 calls/s**).
- **Database Verification**: 6320 calls, 6320 audits, 0 duplicates, 0 missing audits, DB size **5.555 MB**, invariant check passed = **True**.

## 5. Detection Quality (98,000 Valid Synthetic Records)
- **Overall:** TP=23743, FP=613, TN=71587, FN=2057 | **Precision=0.9748**, **Recall=0.9203**, **F1=0.9468**

| Group | TP | FP | FN | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|
| financial_guarantees | 9743 | 0 | 2057 | 1.0 | 0.8257 | 0.9045 |
| pii_exposure | 9000 | 613 | 0 | 0.9362 | 1.0 | 0.9671 |
| privacy_violations | 5000 | 0 | 0 | 1.0 | 1.0 | 1.0 |
| harmful_language | 8000 | 0 | 0 | 1.0 | 1.0 | 1.0 |
| multiple_violations | 4000 | 0 | 0 | 1.0 | 1.0 | 1.0 |
