# VoiceGuard AI

**Enterprise AI Voice Agent Safety, Invariant Verification & Real-Time Monitoring Platform**

VoiceGuard AI evaluates autonomous voice agent conversations—both asynchronously from transcripts and synchronously in real time—against deterministic compliance policies, PII/privacy leakage rules, financial promise guardrails, prompt injection defenses, optional LLM semantic evaluation, and fail-safe system invariants. All audit logs, violations, and real-time sessions persist in PostgreSQL (Supabase) and stream to a modern dark/light cybersecurity React dashboard.

---

## Architecture

```text
┌───────────────────────────┐   HTTPS / WSS (/api/v1/*)   ┌───────────────────────────────────────────────────┐
│  React 19 + Vite SaaS UI  │ ◄─────────────────────────► │  FastAPI Backend (backend/app/main.py)            │
│  9 Views • Dark/Light     │                             │   ├─ REST & WS Routers                            │
│  Live Alert Stream (WS)   │                             │   │    calls, analytics, violations, policies,      │
└───────────────────────────┘                             │   │    reports, benchmarks, agent_guard, realtime   │
                                                          │   ├─ Services (Audit, Realtime, Masking, Analytics) │
┌───────────────────────────┐   Pre-TTS Gate (WS/REST)    │   ├─ Safety Engine                                  │
│  External Voice Agent     │ ──────────────────────────► │   │    ContextAnalyzer, PII/Fin/Privacy/Harmful,    │
│  (Twilio / LiveKit /      │ ◄── ALLOW / FLAG / BLOCK ── │   │    PolicyRegistry, RiskScorer, LLMEvaluator     │
│   Pipecat / Vapi + STT)   │                             │   ├─ InvariantRegistry & Fail-Safe Checker          │
└───────────────────────────┘                             │   └─ SQLAlchemy 2 + Alembic ──► Supabase PostgreSQL │
                                                          └───────────────────────────────────────────────────┘
```

### Key Engineering Principles
- **Authoritative Deterministic Invariants:** Optional LLM semantic evaluation (`LLMSemanticsEvaluator`) enriches detection for indirect/ambiguous/prompt-injection violations, while critical deterministic safety invariants (`InvariantChecker`) remain authoritative and cannot be overridden by an LLM. Missing results, timeouts, or evaluation crashes fail closed (`BLOCK`).
- **Privacy by Default (`TranscriptMaskingService`):** Raw PII (SSNs, PANs, Aadhaar numbers, Luhn-valid cards, emails, phone numbers, OTP/PIN/CVV secrets) is masked before leaving the API, before being sent to external LLM providers, and inside WebSocket alerts, UI transcripts, and `realtime_events`.
- **Transactional Idempotency:** Duplicate submissions are prevented using database primary keys (`calls.call_id`) and composite unique constraints (`realtime_events.(conversation_id, event_id)`).

---

## Technology Stack

- **Backend:** Python `3.13`, FastAPI `0.128.8`, Pydantic `2.14.4`, SQLAlchemy `2.x`, Alembic, PostgreSQL (Supabase via `psycopg`) / SQLite (isolated tests), Uvicorn, WebSockets `16.0`, HTTPX
- **Frontend:** React `19.3.1`, Vite `8.4.1`, Tailwind CSS `4.3.5`, React Router `7.18.7`, Recharts `3.11.3`, Axios `1.22.0`
- **Testing & Benchmarking:** Pytest `9.2.0`, Hypothesis `6.170.28`, Node Test Runner (`node --test`), `psutil`

---

## Features Implemented (Phases 1–5)

1. **Transcript Auditing & Dual-Mode Input (`/audit/new`):**
   - **Mode A (Manual Turn Input):** Speaker selection (`customer` / `agent`), turn-level add/remove, timestamps.
   - **Mode B (Paste Complete Transcript):** Automatic parsing (`Customer: ...` / `Agent: ...`, optional timestamps), validation errors, inline preview/editing, and lossless mode switching.
2. **Hybrid AI Safety Engine & Configurable LLM Provider:**
   - Deterministic detectors (`FIN001–FIN004`, `PII001`, `PRIV001`, `HARM001–HARM004`), Verhoeff Aadhaar checksum, prompt-injection/bypass rules.
   - Complementary `LLMSemanticsEvaluator` (supports `openai_compatible`, `groq`, `anthropic`, `gemini`, `disabled`) with Pydantic response validation, retries, timeouts, and PII masking before external calls.
3. **Formal Invariant Verification & Enforcement (`ALLOW` / `FLAG` / `BLOCK`):**
   - Modular `InvariantRegistry` (enable/disable invariants), non-PII `InvariantAuditLog` persistence, and `POST /api/v1/agent/check` pre-delivery gate.
4. **Phase 4: Real-Time AI Voice Agent Monitoring:**
   - Bidirectional conversation WebSocket (`WS /api/v1/realtime/ws/{conversation_id}`) supporting `session_start`, `customer_message`, `agent_response`, `session_end`, `ping`, safe disconnect/reconnect, and per-session `asyncio.Lock` ordering.
   - Session-bound REST enforcement contract (`POST /api/v1/realtime/enforce`), alert stream (`WS /api/v1/realtime/alerts`), session risk tracking (`realtime_sessions`, `realtime_events`), and timing-safe optional `MONITORING_API_KEY` authentication.
5. **Phase 5: Cybersecurity SaaS Dashboard (9 Views):**
   - **Overview (`/`):** Total/Safe/Flagged/Blocked Calls, Critical Violations, Avg Risk Score KPIs, live session cards, deduplicated WebSocket alert feed.
   - **New Call Audit (`/audit/new`)** & **Call Audits (`/calls`, `/calls/:callId`):** Filtered audit management and CSV export.
   - **Conversation Explorer (`/conversations`):** Split-pane inspection of audited transcripts and live WebSocket sessions with speaker labels and highlighted violations.
   - **Violations (`/violations`):** Paginated violation feed joined with call metadata, detection source, severity, and masked evidence.
   - **Policies (`/policies`):** Read-only PolicyRegistry browser.
   - **Analytics (`/analytics`):** Interactive Recharts charts (violation trends, Safe/Flagged/Blocked trends, risk score histogram, category distribution, agent comparison, and scorecard).
   - **AI Evaluation (`/benchmarks`):** Side-by-side comparison of Deterministic, LLM-Only, and Hybrid evaluation (`hybrid_evaluation_report.json`) plus Stage 6 100k scalability telemetry (`benchmark_summary.json`), displaying unavailable runs transparently without fabricated data.
   - **Settings (`/settings`):** Dark (`#0B1020`) / Light theme toggle, optional WebSocket/HTTP `X-API-Key` credentials, WS reconnect controls, and live InvariantRegistry viewer.
   - **Shared Global Filters:** Date range, agent, severity, violation category, decision, and search synchronized across pages.

---

## Project Structure

```text
voiceguard-ai-main/
├── backend/
│   ├── alembic/             # Database migrations (0001_initial through 0004_realtime_monitoring)
│   ├── app/
│   │   ├── api/             # health, calls, analytics, policies, reports, benchmarks, agent_guard, realtime
│   │   ├── engine/          # context, detectors, policies, risk_scorer, llm_evaluator, invariant_checker, pipeline
│   │   ├── models/          # SQLAlchemy ORM models (6 tables) & Pydantic v2 schemas
│   │   ├── services/        # audit_service, realtime_service, masking_service, analytics_service, report_service, filters
│   │   ├── utils/           # structured JSON logger & domain exceptions
│   │   ├── config.py
│   │   ├── database.py
│   │   └── main.py
│   ├── tests/               # 85 automated Pytest + HTTPX + WebSocket + Hypothesis tests
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   ├── src/
│   │   ├── components/      # Layout, Icons, KpiCard, Badges, Charts, GlobalFilterBar
│   │   ├── context/         # AppContext (theme, global filters, API key, WS alerts)
│   │   ├── hooks/           # useAsyncData
│   │   ├── pages/           # Overview, NewAudit, Calls, CallDetail, ConversationExplorer, Violations, Policies, Analytics, Benchmark, Settings
│   │   ├── services/        # api.js (Axios + X-API-Key interceptor)
│   │   └── utils/           # transcriptParser.js, formatters.js
│   ├── tests/               # 8 automated Node tests (transcriptParser & Phase 5 helpers)
│   ├── package.json
│   └── .env.example
├── benchmark/               # 100k dataset generator, engine/API benchmarks, hybrid LLM evaluation & results/
├── docker-compose.yml
└── README.md
```

---

## Local Development Setup

### 1. Backend (FastAPI + Alembic + Supabase PostgreSQL)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
# Edit backend/.env with DATABASE_URL (Supabase PostgreSQL) and optional LLM / MONITORING_API_KEY settings
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\uvicorn.exe app.main:app --reload --host 0.0.0.0 --port 8000
```

Run the backend test suite (`85` tests):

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

Run frontend unit tests (`8` tests) and production build:

```powershell
cd frontend
npm test
npm run build
```

Access the dashboard at `http://localhost:5173` and Swagger UI at `http://localhost:8000/docs`.

---

## Connecting to Live Voice Calls

VoiceGuard AI operates at the **transcribed text turn layer** as a synchronous pre-TTS guardrail:

1. Your telephony/voice orchestrator (**Twilio Media Streams, LiveKit Agents, Pipecat, Vonage, Vapi, Retell**) runs Speech-to-Text on caller audio and sends customer turns via `WS /api/v1/realtime/ws/{conversation_id}` (`{"type": "customer_message", ...}`).
2. When your voice LLM drafts a candidate reply—**before sending it to Text-to-Speech**—call either `WS /api/v1/realtime/ws/{conversation_id}` (`{"type": "agent_response", ...}`) or `POST /api/v1/realtime/enforce`.
3. Only pass the draft text to TTS if `safe_to_deliver === true` (`ALLOW`); on `BLOCK` (or `FLAG` per policy), suppress TTS playback and deliver a pre-approved fallback response while alerts stream to `/api/v1/realtime/alerts`.

---

## API & WebSocket Endpoints

| Protocol / Method | Endpoint | Description |
|---|---|---|
| `GET` | `/health` & `/api/v1/health` | Service and database readiness probe |
| `POST` | `/api/v1/calls/audit` | Audit a single call transcript (`201`, `409` duplicate, `422` invalid) |
| `POST` | `/api/v1/calls/batch` | Batch audit transcripts with savepoint idempotency |
| `GET` | `/api/v1/calls` | Paginated call history (`search`, `agent_id`, `risk_level`, `category`, `decision`, `start_date`, `end_date`) |
| `GET` | `/api/v1/calls/{call_id}` | Full call metadata, masked transcript, score, decision, violations |
| `GET` | `/api/v1/analytics` & `/trends` | Core analytics summary and daily trends |
| `GET` | `/api/v1/analytics/dashboard` | Filtered Phase 5 KPIs, score histogram, agent comparison, and trends |
| `GET` | `/api/v1/analytics/violations` | Paginated persisted violations with global filters |
| `GET` | `/api/v1/reports/export` | Filtered streaming CSV export (`voiceguard_audit_report.csv`) |
| `GET` | `/api/v1/policies` | Read-only PolicyRegistry list |
| `POST` | `/api/v1/agent/check` | Stateless pre-delivery agent response gate (`ALLOW` / `FLAG` / `BLOCK`) |
| `GET` | `/api/v1/agent/invariants` & `/audit-logs` | Registered invariants and non-PII verification audit logs |
| `WS` | `/api/v1/realtime/ws/{conversation_id}` | Live stateful conversation monitoring & enforcement WebSocket |
| `WS` | `/api/v1/realtime/alerts` | Real-time masked critical/safety violation broadcast stream |
| `POST` | `/api/v1/realtime/enforce` | Session-bound REST pre-delivery enforcement API |
| `GET` | `/api/v1/realtime/sessions` & `/{id}` | Monitored real-time sessions and ordered masked events |
| `GET` | `/api/v1/benchmarks/latest` & `/hybrid` | Stage 6 scalability telemetry and 3-way AI evaluation report |

---

## Known Limitations

1. **Text-Layer Voice Integration:** VoiceGuard AI gates transcribed text replies (`customer_message` / `agent_response` / `proposed_response`); telephony audio transport, STT, and TTS must be orchestrated externally.
2. **Single-Process WebSocket Manager:** `RealtimeConnectionManager` stores active socket sets and per-session locks in memory (no Redis backplane yet for multi-worker horizontal scaling).
3. **LLM Evaluation Availability:** `benchmark/results/hybrid_evaluation_report.json` currently includes measured `deterministic_only` results (`32` synthetic cases, F1 `0.9091`) while `llm_only` and `hybrid_combined` show `skipped_no_api_key` until re-executed with a valid live LLM endpoint and API key.
