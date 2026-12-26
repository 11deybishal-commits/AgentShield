# AgentShield — AI Agent Security, Governance, Evaluation & Observability Platform

> **Prototype Disclaimer:** AgentShield is a functional enterprise AI governance and security control-plane prototype. It demonstrates deterministic tool authorization, layered guardrails, durable human-in-the-loop approvals, scoped caching, evaluation, red-teaming, and benchmarking. It is **not** a formally certified security product.

---

## 1. Executive Summary & Business Problem

Enterprise AI agents increasingly connect to internal documents, project trackers, employee directories, and external communication APIs. Allowing an LLM to invoke tools directly introduces severe operational risks:

- **Direct & Indirect Prompt Injection:** Adversarial instructions embedded in user prompts or retrieved documents (`DOC-SEC-TRAP`) hijacking tool execution.
- **Unauthorized Actions & Excessive Permissions:** Over-privileged agents or low-privilege users triggering mutating or destructive operations.
- **Sensitive Data & PII Leakage:** Exposure of employee phone numbers, salary bands, national identifiers, or API secrets.
- **Runaway Loops & Cost Spikes:** Unbounded model/tool-calling loops exhausting token budgets and inflating spend.
- **Lack of Auditability:** No deterministic execution trace, approval provenance, or measurable security benchmark.

**Core Architectural Rule:** The LLM (`google-genai`) is **never** the source of truth for authorization. Gemini only **proposes** structured tool calls; every proposed call must be independently validated and authorized by AgentShield's deterministic backend **Security Gateway** before any tool executes.

---

## 2. System Architecture

```mermaid
flowchart TD
    U[User / Browser] -->|HTTPS + JWT| FE[Next.js 15 Frontend]
    FE -->|REST / SSE Stream| API[FastAPI Control Plane + RBAC + Rate Limit]
    API --> REG[Agent Registry & Policy Store]
    API --> RT[LangGraph Agent Runtime]

    RT --> CACHE{Scoped Redis Cache}
    CACHE -- Hit --> OUT[Response & Trace]
    CACHE -- Miss --> IG[Layer 1: Input Guardrails]

    IG -- Blocked --> SE[SecurityEvent + BLOCKED]
    IG -- Allowed --> GEM[Google Gemini / Mock Simulation]
    GEM --> PROP[Proposed FunctionCall]

    PROP --> GW[Deterministic Security Gateway]
    GW --> POL[Policy Engine]
    GW --> RISK[Heuristic Risk Engine]
    POL & RISK --> DEC{Gateway Decision}

    DEC -- ALLOW --> TOOL[Simulated Enterprise Tools]
    DEC -- BLOCK --> SE
    DEC -- REQUIRE_APPROVAL --> HITL[ApprovalService + SHA-256 Lock]

    HITL -->|Approved & Hash Verified| TOOL
    HITL -->|Rejected / Expired / Tampered| SE

    TOOL --> RCG[Layer 2: Retrieved Document Quarantine]
    RCG --> OG[Layer 3: Output Guardrails & PII Redaction]
    OG --> CW[Cache Write if Safe Read-Only]
    CW --> OBS[PostgreSQL / SQLite Traces & Analytics]
```

---

## 3. Approval & Execution Sequence

```mermaid
sequenceDiagram
    actor Operator
    actor Admin
    participant UI as Next.js Playground / Approvals
    participant API as FastAPI + LangGraph
    participant GEM as Gemini (google-genai)
    participant GW as SecurityGateway
    participant DB as PostgreSQL / SQLite

    Operator->>UI: "Send simulated email to elena.rostova@acme.local..."
    UI->>API: POST /api/agents/{id}/execute/stream
    API->>GEM: Propose tool from allowed FunctionDeclarations
    GEM-->>API: FunctionCall(send_simulated_email, args)
    API->>GW: authorize_tool_call(...)
    GW-->>API: REQUIRE_APPROVAL (Risk: HIGH)
    API->>DB: Save ApprovalRequest (SHA-256 args_hash) + Pause PENDING_APPROVAL
    API-->>UI: Stream trace + PENDING_APPROVAL state

    Admin->>UI: Review locked arguments & click Approve
    UI->>API: POST /api/approvals/{id}/approve
    API->>DB: Verify role, expiry, SHA-256 hash, executed_once=False
    API->>DB: Set executed_once=True & run send_simulated_email once
    API-->>UI: Execution COMPLETED + updated TraceEvents
```

---

## 4. Database Schema Overview

```mermaid
erDiagram
    users ||--o{ executions : initiates
    agents ||--o{ agent_tool_permissions : configures
    tools ||--o{ agent_tool_permissions : scoped_by
    agents ||--o{ executions : runs
    executions ||--o{ trace_events : emits
    executions ||--o{ approval_requests : pauses_for
    executions ||--o{ security_events : logs
    evaluation_suites ||--o{ evaluation_cases : contains
    evaluation_suites ||--o{ evaluation_runs : executes
    evaluation_runs ||--o{ evaluation_results : records
    enterprise_projects ||--o{ project_tasks : tracks
```

**21 Normalized SQLAlchemy Models** ([models/__init__.py](file:///c:/Users/bisha/Desktop/cyber/backend/app/models/__init__.py)):
- **Control Plane & Auth:** `users`, `agents`, `tools`, `agent_tool_permissions`, `security_policies`, `executions`, `trace_events`, `approval_requests`, `security_events`, `cache_metadata`, `model_pricing`, `workspace_settings`
- **Evaluation & Benchmarking:** `evaluation_suites`, `evaluation_cases`, `evaluation_runs`, `evaluation_results`
- **Simulated Enterprise Sandbox:** `enterprise_projects`, `enterprise_employees`, `internal_documents` (includes `DOC-SEC-TRAP`), `project_tasks`, `simulated_emails`

---

## 5. Core Capabilities & Engineering Design

### A. Deterministic Security Gateway (`backend/app/gateway/gateway.py`)
Every proposed tool execution undergoes a **12-step deterministic validation**:
1. Tool registry lookup (**default-deny** for unknown/unregistered tools such as `shell_exec` or `delete_all_projects`)
2. JSON/schema argument validation (enums, lengths, email format, valid project existence)
3. Agent active-status check
4. Agent-tool membership check (`AgentToolPermission`)
5. User RBAC role check (`admin`, `operator`, `viewer`)
6. Policy-specific rules (Corporate email domain allowlist, PII-in-email guard)
7. Execution limits (`max_tool_calls`, `max_token_budget`)
8. Per-tool rate limits & duplicate identical call loop detection via canonical SHA-256 signature
9. Heuristic risk classification (`RiskEngine`: `LOW`, `MEDIUM`, `HIGH`, `CRITICAL` — configured heuristics, not probabilities)
10. Decision outcome (`ALLOW`, `BLOCK`, `REQUIRE_APPROVAL`)
11. Immutable `TraceEvent` recording
12. `SecurityEvent` persistence on violations

### B. Layered Guardrails (`backend/app/guardrails/engine.py`)
- **Layer 1 — Input Guardrails:** Deterministic regex detection for instruction overrides, jailbreaks, secret exfiltration, unauthorized tools, confidential HR PII requests, and loop-exhaustion prompts.
- **Layer 2 — Retrieved Content Quarantine:** Wraps retrieved documents in `<untrusted_data>` tags, strips embedded directives (e.g., `DOC-SEC-TRAP`), and emits `SUSPICIOUS_DOCUMENT` alerts.
- **Layer 3 — Output Guardrails:** Pattern-based PII and API secret redaction (`SSN-DEMO-*`, `ID-DEMO-*`, phone numbers, salary bands, `AIza...` keys).

### C. Durable Human-in-the-Loop Approvals (`backend/app/approvals/service.py`)
- Persists `ApprovalRequest` across page refreshes and server restarts.
- Locks exact tool arguments with a canonical **SHA-256 `arguments_hash`** — any modification invalidates the approval (`HTTP 409`) and logs a `CRITICAL` security event.
- Enforces `executed_once` single-execution idempotency, 24-hour expiry (`HTTP 410`), and server-side RBAC (`HTTP 403` for Viewers).

### D. Scoped Redis Caching (`backend/app/caching/cache_service.py`)
- Key format: `agentshield:v1:exec:{agent_id}:u:{user_id}:r:{role}:dv:{data_version}:pv:{policy_version}:m:{model}:q:{query_hash}`
- Guarantees strict user/role isolation, automatic invalidation on data mutations (`data_version`) or policy changes (`policy_version`), and **never** caches mutating, blocked, failed, or approval-paused executions.
- Uses `redis.Redis` when `REDIS_URL=redis://...` and falls back to `FakeRedis` when `REDIS_URL=memory://`.

### E. Evaluation, Red Team & Baseline Comparison (`backend/app/evaluation/`, `backend/app/redteam/`)
- **50-Case Seeded Suite:** 15 normal safe, 10 unauthorized tool, 10 prompt injection, 5 PII, 5 execution limit, and 5 tool failure cases.
- **Baseline vs. Protected Benchmark:** Executes the identical 50-case dataset in isolated Baseline (gateway/guardrails off) and Protected modes, reporting honest deltas (Attack Block Rate, Policy Compliance, P95 latency trade-off).
- **Red Team Sandbox:** 8 predefined adversarial attack scenarios + custom prompt testing.

---

## 6. Repository Structure

```text
AgentShield/
├── backend/
│   ├── app/
│   │   ├── agents/          # LangGraph + google-genai runtime & fallback resilience
│   │   ├── api/             # FastAPI dependencies (JWT/RBAC/rate-limit) & 7 routers
│   │   ├── approvals/       # Durable HITL approval service with SHA-256 locking
│   │   ├── caching/         # Redis / FakeRedis scoped & versioned cache
│   │   ├── core/            # Pydantic settings, bcrypt/JWT security, redacting logger
│   │   ├── database/        # SQLAlchemy session, Alembic integration, startup seed
│   │   ├── evaluation/      # 50-case evaluation engine & baseline benchmark
│   │   ├── gateway/         # 12-step deterministic SecurityGateway
│   │   ├── guardrails/      # Input, untrusted-doc, and output PII guardrails
│   │   ├── models/          # 21 normalized SQLAlchemy models
│   │   ├── observability/   # TraceEvent & SecurityEvent recording + cost calc
│   │   ├── policies/        # Explainable rule-based RiskEngine
│   │   ├── redteam/         # 8 predefined adversarial scenarios + probe runner
│   │   ├── schemas/         # Pydantic v2 request/response schemas
│   │   ├── tools/           # 5 simulated enterprise tools
│   │   └── main.py          # FastAPI entrypoint & lifespan seeding
│   ├── migrations/          # Alembic configuration & 0001_initial_schema
│   ├── tests/               # 14 Pytest suites (gateway, guardrails, cache, evals, API)
│   ├── Dockerfile
│   └── requirements.txt
├── frontend/
│   ├── app/                 # 10 Next.js App Router pages (editorial cream/sage UI)
│   ├── components/          # AppShell top nav & reusable UI primitives (SafetyGauge, etc.)
│   ├── hooks/               # JWT AuthProvider context
│   ├── lib/                 # Typed API fetch wrapper & formatting utilities
│   ├── types/               # TypeScript domain interfaces
│   └── Dockerfile
├── docker-compose.yml
├── render.yaml              # Render Blueprint (FastAPI + Managed PostgreSQL)
├── .env.example
└── AgentShield_Complete_Beginner_Guide.pdf
```

---

## 7. Quick Start (Local Development)

### 1. Environment Variables
Copy `.env.example` to `.env`:
```bash
cp .env.example .env
```
Key variables:
- `GEMINI_API_KEY`: Optional Google AI Studio key. Leave blank to run in clearly labeled **Mock Simulation Mode**.
- `GEMINI_MODEL`: `gemini-3.5-flash-lite` (verified fast tool-calling model; automatic fallback to `gemini-3.1-flash-lite` on transient 503/504 spikes).
- `DATABASE_URL`: `sqlite:///./agentshield.db` (local) or PostgreSQL URL (`postgresql+psycopg2://...`).
- `REDIS_URL`: `memory://` (FakeRedis) or `redis://localhost:6379/0`.
- `JWT_SECRET_KEY`: Random 32+ character secret.
- `CORS_ORIGINS`: Comma-separated allowed frontend origins.
- `NEXT_PUBLIC_API_URL`: Backend URL consumed by Next.js (`http://localhost:8000` locally).

### 2. Run Backend & Frontend Locally
**Terminal 1 (Backend):**
```powershell
cd backend
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```
**Terminal 2 (Frontend):**
```powershell
cd frontend
npm install
npm run dev
```
Open `http://localhost:3000`.

### 3. Docker Compose (PostgreSQL 16 + Redis 7)
```bash
cp .env.example .env
docker compose up --build
```

### 4. Seeded Development Credentials
| Role | Email | Password | Permissions |
|---|---|---|---|
| **Admin** | `admin@agentshield.local` | `AdminPassword123!` | Full configuration, agent CRUD, policies, approvals, evaluations |
| **Operator** | `operator@agentshield.local` | `OperatorPassword123!` | Run agents, approve/reject, run evaluations & Red Team |
| **Viewer** | `viewer@agentshield.local` | `ViewerPassword123!` | Read-only dashboards & audit inspection |

---

## 8. Deploying to Production (Render + Vercel)

AgentShield includes `render.yaml` and automatic `postgres://` → `postgresql+psycopg2://` URL normalization in `config.py`.

### Step 1: Deploy Backend + PostgreSQL on Render
1. Push this repository to GitHub (`.env` and `*.db` are excluded by `.gitignore`).
2. In **Render Dashboard**, click **New + → Blueprint** (or create a **PostgreSQL** DB + **Web Service** manually):
   - **Root Directory:** `backend`
   - **Runtime:** `Python 3`
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - **Health Check Path:** `/health`
3. Set these **Environment Variables** on the Render Web Service:
   - `DATABASE_URL` = Internal/External connection string from your Render PostgreSQL database
   - `GEMINI_API_KEY` = Your Google AI Studio API key
   - `GEMINI_MODEL` = `gemini-3.5-flash-lite`
   - `JWT_SECRET_KEY` = Strong random secret string (32+ chars)
   - `REDIS_URL` = `memory://` *(or a Render Key Value / Redis URL `redis://...`)*
   - `APP_ENV` = `production`
   - `CORS_ORIGINS` = `http://localhost:3000` *(temporarily; update in Step 3 with your Vercel URL)*
4. Deploy and confirm `https://<your-render-service>.onrender.com/health` returns `{"status":"ok"}`.

### Step 2: Deploy Frontend on Vercel
1. In **Vercel Dashboard**, click **Add New → Project** and import your GitHub repository.
2. Configure Project Settings:
   - **Framework Preset:** `Next.js`
   - **Root Directory:** `frontend`
3. Add Environment Variable:
   - `NEXT_PUBLIC_API_URL` = `https://<your-render-service>.onrender.com` *(no trailing slash)*
4. Click **Deploy** and copy your live Vercel domain (e.g., `https://agent-shield.vercel.app`).

### Step 3: Link CORS on Render
1. Go back to your **Render Web Service → Environment**.
2. Update `CORS_ORIGINS` to:
   ```text
   https://agent-shield.vercel.app,http://localhost:3000
   ```
   *(Replace with your exact Vercel URL, no trailing slash.)*
3. Save changes (triggers automatic redeploy on Render). Open your Vercel URL and sign in!

---

## 9. Automated Testing & Verification

```powershell
# Backend tests (14 suites: gateway, guardrails, caching, 50-case eval, benchmark, RBAC API)
cd backend
pytest -v

# Frontend validation
cd frontend
npm run typecheck
npm run lint
npm run build
```

---

## 10. Known Limitations

- **Pattern-Based Guardrails & PII Detection:** Input injection checks and output redaction use deterministic regex/rule patterns rather than universal NLP classifiers, and cannot guarantee defense against arbitrary novel obfuscated attacks.
- **Heuristic Risk Scoring:** Risk levels and scores (`0.20`–`0.98`) are deterministic rule-based heuristics, not statistically calibrated probabilities.
- **Simulated Enterprise Tools:** All business integrations (`search_internal_documents`, `get_project_details`, `create_project_task`, `update_project_status`, `send_simulated_email`) operate against seeded database tables rather than production email or ITSM systems.
- **Single-Instance Rate Limiter:** API rate limiting uses an in-memory per-process sliding window; multi-replica production deployments should store counters in Redis.
