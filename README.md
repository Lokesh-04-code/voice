# VoiceGuard AI

**AI Voice Agent Safety & Invariant Verification Platform** (Yubi Engineering Campus Challenge — Problem Statement 4)

VoiceGuard AI is an end-to-end validation, auditing, and observability platform designed to evaluate autonomous voice agent conversation transcripts against deterministic safety policies, PII leakage rules, financial promises, harmful language, and formal system invariants, while computing bounded risk scores (`0–100`) and surfacing real-time insights through a React analytics dashboard.

---

## Architecture

```text
┌──────────────────────┐       HTTP /api/*        ┌──────────────────────────────────────────┐
│  React + Vite SPA    │ ───────────────────────► │  FastAPI Backend (app/main.py)           │
│  (Nginx Port 80 in   │                          │   ├─ API Routers (calls, analytics,        │
│   Docker / 5173 dev) │                          │   │    policies, reports, benchmarks, health) │
└──────────────────────┘                          │   ├─ Services (Audit, Masking, Analytics,  │
                                                  │   │    Report)                             │
                                                  │   ├─ Safety Engine (ContextAnalyzer,       │
                                                  │   │    PII/Financial/Privacy/Harmful,      │
                                                  │   │    PolicyRegistry, RiskScorer)         │
                                                  │   ├─ InvariantChecker (Risk, State, Safety)│
                                                  │   └─ SQLAlchemy ORM ──► SQLite (WAL Mode)  │
                                                  └──────────────────────────────────────────┘
```

### Key Engineering Design
- **Deterministic Safety Core:** Critical safety checks and invariants execute deterministically without depending on probabilistic LLM APIs, while exposing an extensible [`SemanticClassifier`](file:///C:/Users/battala%20vijay%20bhaska/.gemini/antigravity/scratch/voiceguard-ai/backend/app/engine/base.py) protocol hook for future semantic augmentation.
- **Privacy by Default:** Raw PII (phone numbers, Aadhaar-like 12-digit IDs, PAN, emails, Luhn-valid cards, SSNs, OTP/PIN/CVV secrets) is masked in violation `evidence`, API `CallDetailResponse` transcripts, validation error payloads, and exception logs, while preserving original audit records securely in SQLite.
- **Transactional Idempotency:** Duplicate `call_id` submissions are prevented via database primary-key constraints and transactional `IntegrityError` handling (`409 Conflict` on single audits; savepoint-isolated deduplication on batch audits).

---

## Technology Stack

- **Backend:** Python `3.13`, FastAPI `0.128.8`, Pydantic `2.14.4`, SQLAlchemy `2.1.9`, SQLite (WAL mode), Uvicorn `0.55.0`
- **Frontend:** React `19.3.1`, Vite `8.4.1`, Tailwind CSS `4.3.5`, React Router `7.18.7`, Recharts `3.11.3`, Axios `1.22.0`
- **Testing & Benchmarking:** Pytest `9.2.0`, HTTPX `0.28.1`, Hypothesis `6.170.28`, psutil `7.2.2`
- **Deployment:** Docker, Docker Compose, Nginx `1.27-alpine`

---

## Features

1. **Transcript Ingestion & Idempotency:** Single (`POST /api/v1/calls/audit`) and bulk batch (`POST /api/v1/calls/batch`) ingestion with strict Pydantic v2 validation.
2. **Context-Aware Safety Detection Engine:** Clause-level negation, refusal/disclaimer, hypothetical framing, quoting, and cross-turn affirmative promise analysis across Financial Safety, PII Exposure, Privacy Violations, and Harmful Content policies.
3. **Configurable Policy Registry & Risk Scoring:** Declarative `PolicyDefinition` rules (`FIN001–FIN004`, `PII001`, `PRIV001`, `HARM001–HARM004`), evidence deduplication, `[0, 100]` bounded scoring, and enforced safety invariant (`critical` violations cannot be marked `safe` and enforce `risk_score >= 80`).
4. **Formal Invariant Verification:** [`InvariantChecker`](file:///C:/Users/battala%20vijay%20bhaska/.gemini/antigravity/scratch/voiceguard-ai/backend/app/engine/invariant_checker.py) validates in-memory outcomes before persistence and verifies SQLite database integrity.
5. **Transcript Privacy Masking:** [`TranscriptMaskingService`](file:///C:/Users/battala%20vijay%20bhaska/.gemini/antigravity/scratch/voiceguard-ai/backend/app/services/masking_service.py) masks customer and agent turns before returning call details to browsers.
6. **Enterprise React Dashboard (7 Views):** Overview Dashboard (`/`), Call Audit Management (`/calls`), Audit Details (`/calls/:callId`), New Call Audit (`/audit/new`), Safety Analytics (`/analytics`), Read-Only Policy Management (`/policies`), and Performance Benchmark (`/benchmarks`).

---

## Project Structure

```text
voiceguard-ai/
├── backend/
│   ├── app/
│   │   ├── api/             # health, calls, analytics, policies, reports, benchmarks
│   │   ├── engine/          # context, detectors, policies, risk_scorer, invariant_checker, pipeline
│   │   ├── models/          # SQLAlchemy ORM models & Pydantic schemas
│   │   ├── services/        # audit_service, masking_service, analytics_service, report_service
│   │   ├── utils/           # structured JSON logger & domain exceptions
│   │   ├── config.py
│   │   ├── database.py
│   │   └── main.py
│   ├── tests/               # 56 automated Pytest + HTTPX + Hypothesis tests
│   ├── requirements.txt
│   ├── .dockerignore
│   └── Dockerfile
├── frontend/
│   ├── src/
│   │   ├── components/      # Layout, KpiCard, Badges, Charts
│   │   ├── hooks/           # useAsyncData
│   │   ├── pages/           # Overview, Calls, CallDetail, NewAudit, Analytics, Policies, Benchmark
│   │   └── services/        # Centralized Axios API client
│   ├── nginx.conf
│   ├── package.json
│   ├── .dockerignore
│   └── Dockerfile
├── benchmark/               # 100k synthetic dataset generator, engine & API benchmarks, results/
├── sample_data/
├── docs/
├── docker-compose.yml
├── .env.example
├── .dockerignore
├── .gitignore
├── SUBMISSION.md
└── README.md
```

---

## Local Development Setup

### 1. Backend (FastAPI)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Run the backend test suite (`56` tests):

```powershell
cd backend
.\.venv\Scripts\pytest.exe -v
```

### 2. Frontend (React + Vite)

```powershell
cd frontend
npm install
copy .env.example .env
npm run dev
```

Access the local dashboard at `http://localhost:5173` and Swagger UI at `http://localhost:8000/docs`.

---

## Docker Setup (Production Deployment)

1. Copy the root environment template if you want to customize settings:
   ```powershell
   copy .env.example .env
   ```
2. Build and start the stack:
   ```powershell
   docker compose up -d --build
   ```
3. Check service health:
   ```powershell
   docker compose ps
   ```
4. Access the application:
   - Dashboard UI: `http://localhost/`
   - Proxied Health Endpoint: `http://localhost/health` and `http://localhost/api/v1/health`
5. Stop the stack (preserving the persistent SQLite volume `voiceguard_sqlite_data`):
   ```powershell
   docker compose down
   ```
   *(To also remove persistent database volume data: `docker compose down -v`)*

---

## API Documentation

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/health` & `/api/v1/health` | Service and SQLite connectivity readiness probe |
| `POST` | `/api/v1/calls/audit` | Audit a single call transcript (`201 Created`, `409` duplicate, `422` validation error) |
| `POST` | `/api/v1/calls/batch` | Batch audit transcripts (bulk fast-path + per-item idempotency) |
| `GET` | `/api/v1/calls` | Paginated call history (`page`, `page_size`, `search`, `risk_level`, `agent_id`, `start_date`, `end_date`) |
| `GET` | `/api/v1/calls/{call_id}` | Full call metadata, masked transcript, audit score, and violations |
| `GET` | `/api/v1/analytics` | Real-time call counts, safe/unsafe breakdown, critical count, and distributions |
| `GET` | `/api/v1/analytics/trends` | Daily aggregated call volume, average risk score, and violation totals |
| `GET` | `/api/v1/reports/export` | Filtered streaming CSV export (`voiceguard_audit_report.csv`) |
| `GET` | `/api/v1/policies` | Read-only list of configured safety policies |
| `GET` | `/api/v1/benchmarks/latest` | Latest measured Stage 6 benchmark summary (or `status: "pending"` when absent) |

---

## Benchmark Results (Stage 6 — Measured on 100,000 Synthetic Calls)

Measured on Windows 11 (`Intel64 Family 6 Model 140`, 4 physical / 8 logical cores, 7.74 GB RAM, Python 3.13.14) against `benchmark/results/synthetic_calls.jsonl` (`seed=42`, `98,000` valid + `2,000` malformed records) using an isolated SQLite database (`benchmark/results/benchmark_api.db`):

- **Engine Sequential (`100,000` records):** `712.86 calls/s` (`140.28s`), Avg `1.38 ms`, P95 `2.29 ms`, P99 `15.03 ms`, Peak RSS `348.25 MB`.
- **Engine Concurrent (`8` workers, `100,000` records):** `812.92 calls/s` (`123.01s`), P50 `0.72 ms`, P95 `4.94 ms`, P99 `261.28 ms`, `0` consistency mismatches.
- **API Single-Call (`POST /api/v1/calls/audit`, `c=4`, `1,040` reqs):** `8.71 calls/s` (`1,000` `201`, `40` `422`), Avg `404.16 ms`, P95 `996.13 ms`.
- **API Batch (`POST /api/v1/calls/batch`, `10 × 500` calls, `c=2`):** `245.41 calls/s` (`5,000` calls in `20.37s`), `0` failed batches.
- **Traffic Simulations (`100k/day ≈ 1.16 req/s` avg):** Normal 1x (`1.52 /s`), 5x Burst (`4.89 /s`), 10x Burst (`10.70 /s`) — `0` errors.
- **Synthetic Detection Quality (`98,000` valid records):** Precision `0.9748`, Recall `0.9203`, F1 `0.9468` (measured on synthetic labels; not equivalent to production accuracy).

---

## Known Limitations

1. **Deterministic Lexical Scope:** Without an external `SemanticClassifier`, paraphrased or euphemistic violations outside configured regex/context patterns are not detected.
2. **Context Refusal False Negatives:** Mid-sentence `"no ..."` phrases (e.g., `"with no eligibility criteria"`) can trigger refusal suppression on `misleading_financial_claim`.
3. **12-Digit Reference Numbers:** Uncontextualized 12-digit IDs starting with `[2-9]` can match Aadhaar patterns without Verhoeff checksum or NER disambiguation.
4. **SQLite Single-Writer Ceiling:** SQLite WAL handles 100k/day average (~1.16 req/s) and moderate bursts, but multi-worker production scaling (`10x` growth) requires PostgreSQL plus queued async workers.
