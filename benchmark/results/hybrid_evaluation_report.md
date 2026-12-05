# VoiceGuard AI — Deterministic vs. LLM vs. Hybrid Evaluation

- **Generated At:** `2026-12-05T12:46:15.507550+00:00`
- **Dataset Version:** `v1.0.0` (`32` cases: `14` safe, `18` unsafe)
- **Provider / Model:** `disabled` / `gpt-4o-mini` (enabled=`False`)
- **Parameters:** `{"temperature": 0.0, "max_tokens": 1024, "timeout_sec": 15.0, "max_retries": 2, "cost_per_1k_input_tokens": 0.00015, "cost_per_1k_output_tokens": 0.0006}`

| Engine Mode | Status | Precision | Recall | F1 | FPR | FNR | Avg Latency | Cost / Eval |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| deterministic_only | completed | 1.0 | 0.8333 | 0.9091 | 0.0 | 0.1667 | 0.1103 ms (LLM: N/A) | $0.000000 |
| llm_only | skipped_no_api_key | — | — | — | — | — | — | — |
| hybrid_combined | skipped_no_api_key | — | — | — | — | — | — | — |
