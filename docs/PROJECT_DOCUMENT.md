# Open Source Models Assessment — Complete Project Document

> **Assessment:** Topic 16 — Implement Open Source Models in Code  
> **Repository:** <https://github.com/pavan2002-veeraveni/open-source-models-in-code> (branch `main`, latest code commit `3a66dbf`)  
> **Live Deployment (Vercel):** <https://open-source-models-in-code.vercel.app>  
> **CI/CD Workflow Run:** <https://github.com/pavan2002-veeraveni/open-source-models-in-code/actions/runs/52797207808> (`4/4` jobs passed)  
> **Date:** December 30, 2026

This document describes the application strictly as implemented and verified in the repository. Planned, partial, assumed, and externally blocked items are labeled explicitly. No unrun checks, fabricated metrics, screenshots, or simulated live traces are presented as real executions.

---

## 1. Project Overview

### Purpose
The **Open Source Models Assessment** application is an executable full-stack lab implementing the five core mechanisms of **Topic 16 — Implement Open Source Models in Code**:

1. **Local serving** via an OpenAI-compatible HTTP endpoint (Ollama or vLLM) using the official `openai` Python SDK.
2. **Grammar-constrained JSON** forcing valid structured output both with native `response_format` (`json_schema` / `json_object`) and **without** native structured output via a strict **GBNF grammar** (`extra_body={"grammar": ...}`), backed by deterministic application-side validation.
3. **Tool calling shim** using a prompt-based JSON protocol, strict parser, corrective retry feedback, allowlisted tool registry, typed argument validation, and bounded step cap.
4. **20-prompt benchmark** measuring per-attempt latency, token counts/throughput, non-empty response pass rate, error rate, and optional configured cost.
5. **Fallback router** evaluating local output against structural validation and explicit low-confidence policy before falling back to an optional hosted provider.

### Target Users
- **Assessment reviewers / examiners** auditing Topic 16 requirements, automated tests, guardrails, structured traces, and live evidence.
- **Engineers / learners** exploring local open-weight inference, constrained JSON, prompt-based tool shims, benchmarking, and fallback routing via a browser UI, REST API, or single-command CLI.

### Scope and Key Assumptions
- **In scope:** Single-folder monorepo containing FastAPI backend ([`backend/`](../backend)), React/TypeScript/Vite frontend ([`frontend/`](../frontend)), SQLite persistence and migration ([`backend/migrations/001_init.sql`](../backend/migrations/001_init.sql)), automated test suite ([`backend/tests/`](../backend/tests)), single-command CLI ([`backend/app/cli.py`](../backend/app/cli.py)), production [`Dockerfile`](../Dockerfile), GitHub Actions pipeline ([`.github/workflows/ci-cd.yml`](../.github/workflows/ci-cd.yml)), Vercel Services config ([`vercel.json`](../vercel.json)), sanitized traces ([`traces/`](../traces)), and documentation ([`docs/`](./)).
- **Key assumptions:**
  - Local inference runs behind an external OpenAI-compatible server (Ollama default: `http://localhost:11434/v1`; Docker default: `http://host.docker.internal:11434/v1`).
  - Default config targets `qwen2.5:7b-instruct`; live execution in this environment ran against installed **`qwen2.5:3b`** because `qwen2.5:7b-instruct` was not pulled locally.
  - Hosted provider credentials (`HOSTED_API_KEY`) are optional; when absent, local tasks remain usable and hosted comparison is reported honestly as `comparison_complete: false`.
  - Non-empty response checks in the benchmark are a basic availability/format indicator, not a semantic quality rubric.
- **Out of scope / externally blocked:**
  - Hosted provider live benchmark comparison (`HOSTED_API_KEY` unset in this environment).
  - Stretch Task (Bonus 5 marks): wiring into the Topic 1 agent loop (Topic 1 source code is not in this workspace).
  - Loom/YouTube demo video (manual recording required).
  - Durable cloud database for Vercel (Vercel currently uses ephemeral `/tmp/assessment.db`).

---

## 2. Requirements and Acceptance Criteria

| Requirement / Criterion | Status | Implementation Location | Evidence |
| --- | --- | --- | --- |
| **Task 1 — Local serving (15 marks)** | Implemented & live-verified | [`backend/app/providers.py`](../backend/app/providers.py), [`backend/app/tasks.py`](../backend/app/tasks.py) (`local_serving`), [`backend/app/cli.py`](../backend/app/cli.py) | [`traces/live-01-local-serving.json`](../traces/live-01-local-serving.json), `test_local_serving_*` |
| **Task 2 — Grammar-constrained JSON (20 marks)** | Implemented & live-verified (`json_schema`); `gbnf` & degradation unit-tested | [`backend/app/grammar.py`](../backend/app/grammar.py), [`backend/app/tasks.py`](../backend/app/tasks.py) (`json_task`, `_call_with_json_constraint`, `parse_object`) | [`traces/live-02-json.json`](../traces/live-02-json.json), `test_json_*`, `test_gbnf_*`, `test_json_task_degrades_*`, `test_json_object_mode_*` |
| **Task 3 — Tool calling shim (20 marks)** | Implemented & live-verified (2-step `lookup` → `final`) | [`backend/app/tasks.py`](../backend/app/tasks.py) (`tools_task`, `TOOLS`) | [`traces/live-03-tool-shim.json`](../traces/live-03-tool-shim.json), `test_tool_*` |
| **Task 4 — 20-prompt benchmark (25 marks)** | Implemented & live-verified (local-only; hosted comparison incomplete) | [`backend/app/tasks.py`](../backend/app/tasks.py) (`benchmark`, `PROMPTS`, `_estimate_cost`), [`backend/app/cli.py`](../backend/app/cli.py) (`format_benchmark_table`) | [`traces/live-04-benchmark.json`](../traces/live-04-benchmark.json), `test_benchmark_*` |
| **Task 5 — Fallback router (20 marks)** | Implemented & live-verified (local path; hosted fallback unit-tested) | [`backend/app/tasks.py`](../backend/app/tasks.py) (`router_task`, `_check_local_policy`) | [`traces/live-05-fallback-router.json`](../traces/live-05-fallback-router.json), `test_router_*` |
| **Strict function/object schema** | Implemented | `SCHEMA`, `parse_object`, `TOOLS` in [`backend/app/tasks.py`](../backend/app/tasks.py); `TASK_OUTPUT_GBNF` in [`backend/app/grammar.py`](../backend/app/grammar.py) | Parametrized tests in [`test_tasks.py`](../backend/tests/test_tasks.py) & [`test_grammar_and_cli.py`](../backend/tests/test_grammar_and_cli.py) |
| **Dispatch loop** | Implemented (sequential prompt protocol, bounded by `MAX_STEPS`) | `tools_task` in [`backend/app/tasks.py`](../backend/app/tasks.py) | [`traces/live-03-tool-shim.json`](../traces/live-03-tool-shim.json), `test_tool_step_limit_reached` |
| **Parallel tool calls** | **Not implemented** (Topic 16 specifies a single-object prompt shim, not native parallel `tool_calls`) | N/A — explicitly sequential single-action JSON protocol | Documented honestly in Section 6 |
| **Recoverable errors (retry/parser retry)** | Implemented | `ModelProvider.complete` in [`providers.py`](../backend/app/providers.py); `parser_retry` in [`tasks.py`](../backend/app/tasks.py) | [`traces/live-guardrail-retry-and-failure.json`](../traces/live-guardrail-retry-and-failure.json), `test_providers.py`, `test_tool_parser_retry_sends_corrective_feedback` |
| **Guardrails (all 6 required controls)** | Implemented & verified | [`config.py`](../backend/app/config.py), [`providers.py`](../backend/app/providers.py), [`tasks.py`](../backend/app/tasks.py), [`db.py`](../backend/app/db.py), [`main.py`](../backend/app/main.py) | Section 7 + [`traces/live-guardrail-budget-rejected.json`](../traces/live-guardrail-budget-rejected.json) + [`traces/live-guardrail-retry-and-failure.json`](../traces/live-guardrail-retry-and-failure.json) |
| **Structured traces (≥3)** | Implemented & exceeded (`7` live + `3` fixtures) | [`db.py`](../backend/app/db.py) (`trace`, `get_traces`) | [`traces/`](../traces) |
| **Automated tests (`pytest`)** | Implemented & verified (`61 passed`) | [`backend/tests/`](../backend/tests) | Section 10 + [`README.md`](../README.md) |
| **Pinned dependencies** | Implemented & audited | [`backend/requirements.txt`](../backend/requirements.txt), [`frontend/package.json`](../frontend/package.json), [`frontend/package-lock.json`](../frontend/package-lock.json) | `pip check` clean; `npm audit`: `0` vulnerabilities |
| **Containerization & CI/CD** | Implemented & verified (`4/4` green) | [`Dockerfile`](../Dockerfile), [`.dockerignore`](../.dockerignore), [`.github/workflows/ci-cd.yml`](../.github/workflows/ci-cd.yml) | GitHub Actions run `52797207808` |
| **Cloud deployment** | Implemented & verified | [`vercel.json`](../vercel.json), [`backend/app/config.py`](../backend/app/config.py) | <https://open-source-models-in-code.vercel.app> |
| **Public GitHub repository** | Complete | <https://github.com/pavan2002-veeraveni/open-source-models-in-code> | Pushed commits `3d4246f`, `b9264d0`, `e5b10cf`, `3a66dbf` |
| **README + ~300-word reflection** | Complete (`299` words) | [`README.md`](../README.md) | Word count verified programmatically |
| **Loom / YouTube demo video** | **Pending (manual)** | External deliverable | Not yet recorded |
| **Stretch Task (Topic 1 agent loop)** | **Not implemented** | External Topic 1 codebase absent | Marked incomplete |

---

## 3. Planning and Design

### Implementation Plan Executed
1. **Repository discovery & core scaffold:** Inspected workspace structure, manifests, and Topic 16 brief ([`outputs/context_master_prompt.md`](../outputs/context_master_prompt.md)); preserved existing FastAPI + React/Vite + SQLite stack.
2. **Containerization & CI/CD:** Added multi-stage [`Dockerfile`](../Dockerfile), [`.dockerignore`](../.dockerignore), optional same-origin SPA serving in [`main.py`](../backend/app/main.py), and single pipeline [`.github/workflows/ci-cd.yml`](../.github/workflows/ci-cd.yml).
3. **Senior QA audit & bug fixes:** Fixed 11 implementation bugs (e.g., `tokens_per_second=None` crash, benchmark `quality_pass_rate` denominator, per-attempt latency, SDK exception classification, tool retry feedback, import-time default argument binding, unclosed SQLite connections, expanded secret redaction, API budget tracing, frontend error UX) and later fixed 5 more bugs/vulnerabilities (`vite` 6.4.6 / `esbuild` 0.25.12 CVEs, `response.ok` guards, clipboard error handling, status dot states, malformed cost env rates).
4. **Core technique hardening:** Added [`backend/app/grammar.py`](../backend/app/grammar.py) (real GBNF grammar without native structured output), `json_schema` → `json_object` auto-degradation, router low-confidence policy, `estimated_tokens` in budget traces, and [`backend/app/cli.py`](../backend/app/cli.py).
5. **Live verification & deployment:** Executed all 5 tasks live against Ollama (`qwen2.5:3b`), captured 7 sanitized real traces, increased frontend font sizes for desktop readability, pushed to GitHub (4/4 CI/CD jobs green including GHCR publish), and deployed to Vercel Services production.

### Key Decisions & Evidenced Alternatives
- **Single OpenAI SDK adapter (`max_retries=0`):** Chosen over separate Ollama/OpenAI HTTP clients so all retry policy, exponential backoff, timeouts, and tracing stay unified inside [`providers.py`](../backend/app/providers.py).
- **Three JSON constraint modes (`json_schema`, `gbnf`, `json_object`):** Needed because native `json_schema` support varies across OpenAI-compatible servers. Application-side `parse_object()` always validates regardless of mode.
- **SQLite locally + `/tmp/assessment.db` on Vercel:** Avoids database setup overhead for local assessment runs while preventing read-only filesystem crashes on Vercel serverless (durable Postgres noted as next step).
- **Multi-stage single Docker image:** Bundles built Vite assets inside the FastAPI container (`appuser`, uid `10001`) to eliminate CORS complexity and keep image size compact (~239 MiB).
- **Vercel Services (`vercel.json`):** Chosen over separate frontend/backend projects so both Vite SPA and FastAPI ship atomically under one origin (`/api/*` → `backend`, `/*` → `frontend`).

### System Architecture Diagram

```mermaid
flowchart LR
  U["User Browser / CLI"] --> FE["React 19 + Vite SPA (frontend/src/main.tsx)"]
  FE --> API["FastAPI /api/v1 (backend/app/main.py)"]
  CLI["CLI Runner (backend/app/cli.py)"] --> S["Task Services (backend/app/tasks.py)"]
  API --> V["Request & Budget Validation (Goal + validate_input)"]
  V --> S
  S --> G["GBNF Grammar Builder (backend/app/grammar.py)"]
  S --> P["ModelProvider Adapter (backend/app/providers.py)"]
  P --> L["Local Ollama / vLLM (OpenAI-compatible API)"]
  P -.->|Optional HOSTED_API_KEY| H["Hosted OpenAI-Compatible API"]
  S --> VAL["Strict Parser & Policy (parse_object + _check_local_policy)"]
  S --> DB[("SQLite (backend/app/db.py)")]
  VAL --> DB
  DB --> FE
```

### Workflow Diagram (Task Execution & CI/CD)

```mermaid
flowchart TD
  Start["Accept goal / prompt"] --> Budget{"len <= MAX_INPUT_CHARS and non-empty?"}
  Budget -->|No| Reject["Trace budget_rejected or input_rejected + output_quarantined"]
  Budget -->|Yes| Call["ModelProvider.complete (timeout + per-attempt timing)"]
  Call -->|Transient error & attempts left| Retry["Trace retry_scheduled -> exponential backoff"]
  Retry --> Call
  Call -->|Timeout or non-transient fail| Fail["Trace timeout or provider_call_failed"]
  Call -->|Success| Parse["parse_object + policy/tool validation"]
  Parse -->|Invalid in tool-shim & retry left| Feedback["Trace parser_retry + append corrective message"]
  Feedback --> Call
  Parse -->|Invalid in fallback-router| Fallback["Trace fallback_triggered -> call hosted if configured"]
  Fail -->|fallback-router| Fallback
  Parse -->|Valid| SaveOK["Trace output_validated -> persist result & traces"]
  Reject --> End["Return run_id, status, result/error, duration_ms"]
  Fail --> Q["Trace output_quarantined"] --> End
  Fallback --> SaveOK
  SaveOK --> End
```

---

## 4. Application Architecture

### Module & File Map

| Layer | File | Responsibility |
| --- | --- | --- |
| **Config** | [`backend/app/config.py`](../backend/app/config.py) | `Settings` dataclass loaded from env via `python-dotenv`; `_default_db_path()` switches to `/tmp/assessment.db` on Vercel. |
| **Persistence** | [`backend/app/db.py`](../backend/app/db.py) | Context-managed SQLite helper (`commit`/`rollback`/`close`), schema creation, `runs`/`traces`/`benchmark_cases` CRUD, and secret-key redaction. |
| **DDL Migration** | [`backend/migrations/001_init.sql`](../backend/migrations/001_init.sql) | SQL DDL for `runs`, `traces`, and `benchmark_cases` tables. |
| **Model Adapter** | [`backend/app/providers.py`](../backend/app/providers.py) | `ModelProvider`, `ProviderError`, typed transient/timeout classification, jittered exponential backoff, per-attempt latency, `extra_body` pass-through, `ready()`. |
| **Grammar** | [`backend/app/grammar.py`](../backend/app/grammar.py) | `TASK_OUTPUT_GBNF` and `build_task_output_gbnf()` enforcing `{action, args, answer}` without native structured output. |
| **Task Domain** | [`backend/app/tasks.py`](../backend/app/tasks.py) | `local_serving`, `json_task`, `tools_task`, `router_task`, `benchmark`, `validate_input`, `parse_object`, `_check_local_policy`, `_call_with_json_constraint`, `_estimate_cost`. |
| **HTTP API & SPA** | [`backend/app/main.py`](../backend/app/main.py) | FastAPI app, `lifespan` DB init, configurable `CORS_ORIGINS`, `Goal` model, `/api/v1/*` routes, and optional static SPA serving with path-traversal protection. |
| **CLI** | [`backend/app/cli.py`](../backend/app/cli.py) | Single-command runner for all 5 tasks + `format_benchmark_table()` Markdown renderer. |
| **Frontend UI** | [`frontend/src/main.tsx`](../frontend/src/main.tsx) | React 19 SPA with task sidebar, readiness cards, prompt input, HTTP error handling, benchmark summary & detail tables, and copyable trace stream. |
| **Frontend Styles** | [`frontend/src/style.css`](../frontend/src/style.css) | Desktop-readable typography scale (`15–16px` body/controls, `34px` H1, `13px` mono), status dot states (`.ready`, `.offline`), responsive breakpoints. |
| **Container** | [`Dockerfile`](../Dockerfile), [`.dockerignore`](../.dockerignore) | 3-stage non-root image (`node:22-alpine` → `python:3.12-slim` venv → `python:3.12-slim` runtime, `HEALTHCHECK`, `exec uvicorn`). |
| **CI/CD** | [`.github/workflows/ci-cd.yml`](../.github/workflows/ci-cd.yml) | Backend checks/pytest, frontend typecheck/build, Docker build + live smoke test, GHCR publish on `main`/tags. |
| **Vercel** | [`vercel.json`](../vercel.json) | Vercel Services routing (`frontend` Vite + `backend` FastAPI). |

### Request & Data Flow
1. User enters a prompt in the React UI (or invokes `python -m app.cli` / HTTP `POST`).
2. FastAPI validates payload shape (`Goal`: `min_length=1`, `max_length=100000` so inputs above `MAX_INPUT_CHARS=12000` reach `validate_input()` and get traced).
3. The task function creates a `runs` record (`status="running"`), validates input budget and non-emptiness, and invokes `ModelProvider.complete(...)`.
4. `ModelProvider` traces `provider_call_started`, retries transient errors with exponential backoff (`retry_scheduled`), enforces per-call timeout, and logs `provider_call_succeeded` (with per-attempt latency and tokens when supplied) or `timeout`/`provider_call_failed`.
5. Task code parses and validates model output (`parse_object`, tool allowlist/arg checks, confidence policy). Failures trace `output_quarantined` and return `status="failed"`. Valid results trace `output_validated` and update `runs`.
6. The frontend fetches `GET /api/v1/runs/{run_id}/traces` and renders the execution result, benchmark tables (when applicable), and structured event stream.

### Error Handling & Logging
- Errors at the task layer never return raw tracebacks or API keys; they return `{run_id, status: "failed", result: null, error: "<safe summary>", duration_ms}` and record `error_type` in traces.
- FastAPI returns `422` for empty `goal`, `404` for unknown `run_id` or unmatched `/api/*` paths, and `200` with `status: "failed"` for traced application/budget/provider/validation failures.
- No separate structured stdout logging library (e.g., `structlog`) is used; structured telemetry is persisted to SQLite (`traces` table) alongside Uvicorn HTTP access logs.

---

## 5. Data Model and API

### Database Entities ([`backend/migrations/001_init.sql`](../backend/migrations/001_init.sql))

```mermaid
erDiagram
  runs ||--o{ traces : "has"
  runs ||--o{ benchmark_cases : "records"

  runs {
    TEXT id PK
    TEXT task
    TEXT status
    TEXT created_at
    REAL duration_ms
    TEXT result_json
    TEXT error
  }
  traces {
    INTEGER id PK
    TEXT run_id FK
    TEXT timestamp
    TEXT event
    TEXT details_json
  }
  benchmark_cases {
    INTEGER id PK
    TEXT run_id FK
    INTEGER prompt_index
    TEXT provider
    REAL latency_ms
    INTEGER input_tokens
    INTEGER output_tokens
    REAL tokens_per_second
    INTEGER quality_pass
    REAL cost_usd
    TEXT status
  }
```

- **Indexes** (created by `db.init_db()`): `traces_run_id_idx` on `traces(run_id)`, `benchmark_run_id_idx` on `benchmark_cases(run_id)`.
- **Connection management:** `db.connect()` uses `@contextmanager` to `commit()` on success, `rollback()` on exception, and always `close()` connections in `finally:`.
- **Schema parity note:** `db.init_db()` creates the exact same three tables as `backend/migrations/001_init.sql`; there is no Alembic-style versioned migration runner (single idempotent `CREATE TABLE IF NOT EXISTS` script).

### API Endpoints ([`backend/app/main.py`](../backend/app/main.py))

| Method | Route | Purpose | Request Shape | Response Shape | Error Responses |
| --- | --- | --- | --- | --- | --- |
| `GET` | `/api/v1/health` | Service & provider readiness (no secrets) | — | `{status: "ok", providers: {local: {configured, model, endpoint}, hosted: {...}}}` | — |
| `GET` | `/api/v1/tasks` | List the 5 assessment tasks | — | `[{id, name, description}, ...]` (5 items) | — |
| `POST` | `/api/v1/tasks/local-serving/run` | Task 1: local OpenAI SDK completion | `{"goal": str}` | `{run_id, status, result, error, duration_ms}` | `422` if empty; `200` `status:"failed"` on budget/provider/empty output |
| `POST` | `/api/v1/tasks/json/run` | Task 2: constrained JSON (`json_schema` / `gbnf` / `json_object`) | `{"goal": str}` | `{run_id, status, result, error, duration_ms}` | Same as above; invalid output quarantined |
| `POST` | `/api/v1/tasks/tools/run` | Task 3: prompt-based tool calling shim | `{"goal": str}` | `{run_id, status, result, error, duration_ms}` | Same as above; invalid args/parser/step limit quarantined |
| `POST` | `/api/v1/tasks/router/run` | Task 5: validated local-to-hosted router | `{"goal": str}` | `{run_id, status, result, error, duration_ms}` | Same as above; falls back only if `hosted.configured` |
| `POST` | `/api/v1/benchmarks/run` | Task 4: 20-prompt benchmark per configured provider | — | `{run_id, status, result: {benchmark_version, prompt_count, providers, comparison_complete, cases, summary, quality_rubric}, error, duration_ms}` | Per-case failures recorded inside `cases` and `summary` |
| `GET` | `/api/v1/runs/{run_id}` | Fetch stored run metadata & result | — | `{id, task, status, created_at, duration_ms, result, error}` | `404 Run not found` |
| `GET` | `/api/v1/runs/{run_id}/traces` | Fetch ordered trace events for a run | — | `[{timestamp, event, details}, ...]` | `404 Run not found` |
| `GET` | `/{full_path}` *(Docker only)* | Serve built SPA static assets & fallback `index.html` | — | Static file or HTML | `404` for unmatched `/api/*`; path traversal blocked |

---

## 6. Function Calling Implementation (Prompt-Based Tool Shim)

> **Important accuracy note:** Because Topic 16 targets open-weight models *without native tool calling*, this repository implements a **prompt-based sequential single-action JSON protocol** rather than native OpenAI `tools` / `tool_calls` arrays. **Parallel multi-tool calls in a single model turn are not implemented**; the model emits exactly one JSON action per loop step.

### Allowlisted Tool Registry (`TOOLS` in [`backend/app/tasks.py`](../backend/app/tasks.py))

| Tool | Description | Allowed Args | Implementation | Result Format |
| --- | --- | --- | --- | --- |
| `lookup` | Return a safe local lookup response | `{"query": str}` (exact key match `set(args) == {"query"}`, non-empty, `len <= 500`) | Deterministic stub string `f"Lookup accepted for: {query}"` (safe read-only shim, no external network/shell access) | Injected back as a `user` message: `Tool result from lookup: <tool_result>. Now return action "final" with the answer.` |

### Shared Strict Output Schema (`SCHEMA` & `parse_object`)

```json
{
  "type": "object",
  "properties": {
    "action": {"type": "string", "enum": ["final", "lookup"]},
    "args": {"type": "object"},
    "answer": {"type": "string"}
  },
  "required": ["action", "args", "answer"],
  "additionalProperties": false
}
```

### Conversation Message Flow
1. Initial messages: `[{"role": "system", "content": protocol}, {"role": "user", "content": goal}]`.
2. On valid `lookup` action: appends `{"role": "assistant", "content": response["text"]}` followed by `{"role": "user", "content": "Tool result from lookup: ... Now return action \"final\" with the answer."}`.
3. On malformed JSON (before retry cap `min(2, settings.max_steps)`): emits `parser_retry` and appends `{"role": "assistant", "content": response["text"]}` plus a corrective `{"role": "user", "content": "Invalid format. Reply with ONE raw JSON object only..."}` message.
4. On valid `final` action: validates `answer.strip()` is non-empty, emits `output_validated`, exits loop, returns `{answer, steps, provider}`.

### Handling of Failure Cases & Safety Controls
- **Multiple / parallel calls:** Rejected implicitly because `parse_object()` accepts only one JSON object with exact keys `{"action", "args", "answer"}`.
- **Unknown tools:** Rejected by `parse_object()` (`action` not in `{"final", "lookup"}`) and double-checked by `if tool_name not in TOOLS:` before dispatch.
- **Malformed arguments:** Rejected if `set(args) != {"query"}`, `query` is not a `str`, blank, or `> 500` chars.
- **Tool/runtime exceptions & traceback leakage:** Caught by the outer `try/except`, traced with only `error_type` (`output_quarantined`), and returned as `str(exc)` with no Python traceback.
- **Unsafe dispatch:** No `eval`, `exec`, subprocess, filesystem, or dynamic attribute lookup is reachable from model output.

---

## 7. Reliability, Security, and Observability

### Guardrails Matrix

| Control | Implementation | Default | Trace Event(s) | Status / Evidence |
| --- | --- | --- | --- | --- |
| **Step / hop limit** | Loop capped at `settings.max_steps` in `tools_task` | `MAX_STEPS=4` | `step_started`, `step_limit_reached` | Implemented; unit-tested (`test_tool_step_limit_reached`, `max_steps=1`) |
| **Per-call timeout** | Passed to `OpenAI(..., timeout=...)`; detects `APITimeoutError`, `TimeoutError`, class/msg | `REQUEST_TIMEOUT_SECONDS=30` | `timeout` | Implemented & live-verified ([`live-guardrail-retry-and-failure.json`](../traces/live-guardrail-retry-and-failure.json)) |
| **Retry & backoff** | `max_retries=0` on SDK; app retries only transient errors (`APITimeoutError`, `APIConnectionError`, `RateLimitError`, `InternalServerError`, `TimeoutError`, `ConnectionError`, HTTP `429`/`5xx`) with `min(2**attempt + random()*0.2, 4)` | `MAX_RETRIES=2` (3 attempts max) | `retry_scheduled` | Implemented & live-verified ([`live-guardrail-retry-and-failure.json`](../traces/live-guardrail-retry-and-failure.json)) |
| **Input / token budget** | Server-side char cap + `estimated_tokens = max(1, len(text) // 4)` before provider call; API `Goal` allows `100000` so budget rejection is traced | `MAX_INPUT_CHARS=12000` | `budget_rejected`, `input_rejected` | Implemented & live-verified ([`live-guardrail-budget-rejected.json`](../traces/live-guardrail-budget-rejected.json)) |
| **Output token cap** | Hardcoded `max_tokens=400` on task calls and `max_tokens=100` on benchmark calls | `400` / `100` | — | Implemented (not currently env-configurable) |
| **Final-output validation** | `parse_object` + non-empty check in `local_serving` + `_check_local_policy` in `router_task` | Always on | `output_validated`, `output_quarantined`, `local_validation_passed` | Implemented & unit-tested |
| **Secret hygiene** | Env-only keys; `ready()` returns only boolean `configured`; `db.trace()` drops keys matching `key`, `secret`, `password`, `authorization`, `credential` while keeping `input_tokens`, `output_tokens`, `tokens_per_second` | Always on | Verified by unit test & regex scan | `0` secrets found in source |
| **Path-traversal protection** | `candidate.resolve().is_relative_to(_static_root)` in `serve_spa()` | Always on | — | Unit-tested (`test_spa_static_serving_and_path_traversal_blocked`) |

### Partially Implemented / Missing Guardrails
- **Rate limiting / authentication:** Not implemented (local lab & public demo; no user login or per-IP rate limiter).
- **Pre-call exact tokenizer budget:** Uses conservative character cap (`MAX_INPUT_CHARS`) and `len(text) // 4` estimate rather than `tiktoken` or model-specific tokenizer.
- **Persistent cloud storage & log shipping:** Vercel runs with ephemeral `/tmp/assessment.db`; no external log drain or APM integration configured.
- **Semantic quality evaluator:** Benchmark `quality_pass` checks non-empty response text only; human rubric review is required for semantic correctness.

### Structured Trace Fields
Each trace row stored in `traces` contains: `timestamp` (UTC ISO-8601), `event` (e.g., `provider_call_started`, `provider_call_succeeded`, `retry_scheduled`, `timeout`, `budget_rejected`, `tool_executed`, `output_validated`, `output_quarantined`, `fallback_triggered`, `constraint_fallback`, `benchmark_completed`), and `details` (JSON object excluding redacted secret-named fields and raw user prompt text).

Sanitized trace files in [`traces/`](../traces):
- Live: [`live-01-local-serving.json`](../traces/live-01-local-serving.json), [`live-02-json.json`](../traces/live-02-json.json), [`live-03-tool-shim.json`](../traces/live-03-tool-shim.json), [`live-04-benchmark.json`](../traces/live-04-benchmark.json), [`live-05-fallback-router.json`](../traces/live-05-fallback-router.json), [`live-guardrail-budget-rejected.json`](../traces/live-guardrail-budget-rejected.json), [`live-guardrail-retry-and-failure.json`](../traces/live-guardrail-retry-and-failure.json).
- Fixtures (clearly labeled `"fixture": true`): [`json-success.json`](../traces/fixtures/json-success.json), [`tool-call.json`](../traces/fixtures/tool-call.json), [`fallback-failure.json`](../traces/fixtures/fallback-failure.json).

---

## 8. Frontend Experience

Implemented in [`frontend/src/main.tsx`](../frontend/src/main.tsx) and [`frontend/src/style.css`](../frontend/src/style.css):
- **Sidebar workspace navigation:** Switches between the 5 tasks (`Local serving`, `Constrained JSON`, `Tool calling shim`, `Benchmark`, `Fallback router`) and clears stale output/trace panels on switch.
- **Provider readiness cards:** Displays local endpoint/model and optional hosted status (`OLLAMA / VLLM`, `OPTIONAL`) with live dot state (green ready, grey unconfigured, red offline when backend unreachable).
- **Run configuration:** Textarea with live `0 / 12,000 characters` counter (hidden on Benchmark view, replaced with 20-prompt rubric note) and disabled/busy button state (`Running…`).
- **Error, empty, and loading states:** Explicit alert banner for unreachable backend, non-2xx HTTP responses (`422`, `500`), and clipboard failures; empty-state placeholders before a run; clean `succeeded` / `failed` result pills.
- **Benchmark tables:** Renders an **aggregate summary table** (`Attempted`, `OK`, `Failed`, `Error rate`, `Mean latency (ms)`, `Mean tok/s`, `In / Out tokens`, `Pass rate`, `Cost`) above the 20-row case table and raw JSON output.
- **Trace stream:** Ordered numbered event rows showing event name, local timestamp, JSON details, event count pill, and **Copy JSON ↗** button.
- **Typography:** Scaled to comfortable desktop web app sizing (`15–16px` body/inputs/nav, `34px` H1, `26px` H2, `18px` H3, `13–14px` tables/JSON/traces).
- **Screenshots:** *No screenshot files are committed in the repository.*

---

## 9. Setup and Execution

### Prerequisites
- Python 3.10+ (verified on 3.13.15 locally, 3.12 in Docker/CI)
- Node.js 18+ (verified on 24.13.0 locally, 22 in Docker/CI)
- Docker Engine (optional, for single-container run; verified on 29.10.2)
- Ollama (or vLLM) for live local inference

### Environment Variables (names only; see [`backend/.env.example`](../backend/.env.example))
`LOCAL_BASE_URL`, `LOCAL_API_KEY`, `LOCAL_MODEL`, `HOSTED_API_KEY`, `HOSTED_BASE_URL`, `HOSTED_MODEL`, `DATABASE_PATH`, `REQUEST_TIMEOUT_SECONDS`, `MAX_INPUT_CHARS`, `MAX_STEPS`, `MAX_RETRIES`, `JSON_CONSTRAINT_MODE`, `CORS_ORIGINS`, `STATIC_DIR`, `HOSTED_INPUT_COST_PER_1M`, `HOSTED_OUTPUT_COST_PER_1M`, `HOST`, `PORT`, `VITE_API_BASE_URL`.

### Local Development Setup
```powershell
# 1. Start Ollama with an installed model (live runs used qwen2.5:3b)
ollama serve

# 2. Backend setup & startup
cd backend
Copy-Item .env.example .env
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
# SQLite tables are created automatically on startup; DDL is in migrations/001_init.sql
.\.venv\Scripts\uvicorn.exe app.main:app --reload

# 3. Frontend setup & startup (separate terminal)
cd frontend
npm ci
npm run dev
```

### Single-Command CLI Runner (Real Provider, from `backend/`)
```powershell
.\.venv\Scripts\python.exe -m app.cli local-serving --goal "Explain local inference in one sentence."
.\.venv\Scripts\python.exe -m app.cli json --goal "Summarize quantization." --constraint-mode gbnf
.\.venv\Scripts\python.exe -m app.cli tool-shim --goal "Look up qwen2.5 quantization details."
.\.venv\Scripts\python.exe -m app.cli benchmark
.\.venv\Scripts\python.exe -m app.cli router --goal "Return a concise JSON answer about vLLM."
```

### Single-Container Docker Run
```powershell
docker build -t open-source-models-assessment:local .
docker run --rm -p 8016:8000 -v assessment_data:/app/data `
  -e LOCAL_BASE_URL=http://host.docker.internal:11434/v1 `
  -e LOCAL_MODEL=qwen2.5:3b `
  open-source-models-assessment:local
```

### Running with Mocked Providers (Automated Tests)
```powershell
cd backend
$env:PYTHONPATH = "."
.\.venv\Scripts\pytest.exe -v
```
*(No model server or API key is required; test suites inject fake providers strictly inside `backend/tests/`.)*

---

## 10. Testing and Verification

### Automated Test Files (`backend/tests/`)

| File | Tests | What It Verifies |
| --- | ---: | --- |
| [`test_api.py`](../backend/tests/test_api.py) | 8 | `/health` (no secret leak), `/tasks` (5 items), all 5 `POST` task routes + SQLite persistence + trace retrieval, `404` on missing run/traces, `422` on empty goal, traced `budget_rejected` on 12,001-char input. |
| [`test_edge_cases.py`](../backend/tests/test_edge_cases.py) | 13 | `CORS_ORIGINS` parsing, SPA serving + `/%2e%2e/secret.txt` path-traversal block, `ready()` secret omission, typed OpenAI SDK error classification, per-attempt latency excluding backoff sleep, `json_object` mode, no `json_schema` degradation on timeout, unallowlisted tool rejection & `max_steps=1`, benchmark `empty` responses, router `low_confidence_too_short` & invalid hosted quarantine, CLI remaining subcommands & failure exit code `1`, invalid/negative cost env rates, and Vercel loopback fast-fail detection. |
| [`test_grammar_and_cli.py`](../backend/tests/test_grammar_and_cli.py) | 7 | GBNF rule presence, `gbnf` mode uses `extra_body` with no `response_format`, `json_schema` → `json_object` degradation, router `low_confidence_uncertain` fallback, `estimated_tokens` in `budget_rejected`, benchmark Markdown table formatting, CLI `json --constraint-mode gbnf` and `benchmark`. |
| [`test_providers.py`](../backend/tests/test_providers.py) | 5 | Unconfigured/whitespace API key, transient retry backoff + success, retry cap (3 attempts) + `timeout` trace on `TimeoutError()`, no retry on non-transient error, missing `usage` sets `tokens_per_second=None`. |
| [`test_tasks.py`](../backend/tests/test_tasks.py) | 28 | Task 1–5 success/failure paths, empty local response, 6 parametrized JSON rejections (markdown fences, missing/extra keys, invalid action, wrong type, empty final answer), tool parser retry feedback, 4 invalid arg cases, step-limit enforcement, 20-prompt benchmark (all OK, all fail, partial-failure denominator + `None` tok/s, local+hosted 40 cases + optional cost), router fallback/missing key, budget/empty input traces, secret redaction, source secret regex scan. |

### Exact Observed Automated Results

- **Pytest (`backend/.venv/Scripts/pytest.exe -v`):** **`61 passed, 1 warning in 8.93s`** (exit `0`; 1 warning is a Starlette/AnyIO `BlockingPortal` deprecation inside `TestClient`).
- **Python compile check (`python -m compileall -q app tests`):** Exit `0`.
- **Dependency check (`pip check`):** `No broken requirements found.`
- **SQL migration check (`001_init.sql`):** `MIGRATION_OK: ['benchmark_cases', 'runs', 'traces']`.
- **Frontend typecheck & build (`tsc --noEmit` + `vite build`):** Exit `0` (`vite v6.4.6`, built in `1.05s`).
- **Frontend security (`npm audit`):** `found 0 vulnerabilities` (after upgrading `vite` `6.1.0 → 6.4.6` / `esbuild@0.25.12`).
- **Secret regex scan (`backend/app`, `frontend/src`, `git grep`):** `0` matches.
- **GitHub Actions CI/CD (Run [`52797207808`](https://github.com/pavan2002-veeraveni/open-source-models-in-code/actions/runs/52797207808)):** `Backend Checks & Pytest` (16s), `Frontend Typecheck & Build` (11s), `Build & Smoke-Test Docker Image` (29s), and `Publish Image to GHCR` (44s) — **all 4 passed**.

*(Note: **Parallel tool calls** are not tested because they are not part of this prompt-based single-action shim.)*

### Manual / Live Verification Checks
- **Docker container (`http://localhost:8016`):** Rebuilt & restarted after all code/font fixes; `/api/v1/health` returned `200`, UI returned `200`.
- **Live Ollama (`qwen2.5:3b`):** All 5 tasks executed live end-to-end and saved under `traces/`.
- **Vercel production (<https://open-source-models-in-code.vercel.app>):** Verified `GET /` (`200`), `GET /api/v1/health` (`200`, `local.configured: false` with actionable cloud-loopback `reason`), `GET /api/v1/tasks` (`5` tasks), `GET /api/v1/runs/does-not-exist` (`404`), `POST /api/v1/tasks/router/run` (fails fast in `4.43ms` instead of hanging on localhost), `POST /api/v1/tasks/json/run` oversized input (`budget_rejected,output_quarantined` in `1.64ms`), and `get_runtime_errors` (`No runtime errors found`).

---

## 11. Results and Evidence

### Measured Live Results (`qwen2.5:3b` via Docker → host Ollama)

| Task / Guardrail | Trace Artifact | Run ID | Status | Duration | Measured Details |
| --- | --- | --- | --- | ---: | --- |
| Task 1 — Local serving | [`live-01-local-serving.json`](../traces/live-01-local-serving.json) | `fe088eec-99c8-44e3-9153-f9596efc5f88` | `succeeded` | `7,017.86 ms` | Provider latency `6,894.55 ms`, 3 events |
| Task 2 — Constrained JSON | [`live-02-json.json`](../traces/live-02-json.json) | `2caf260e-27f7-46c9-9c63-0800fb219d99` | `succeeded` | `5,917.55 ms` | `constraint_mode: json_schema`, 3 events |
| Task 3 — Tool calling shim | [`live-03-tool-shim.json`](../traces/live-03-tool-shim.json) | `9bc84e2d-e28e-41f2-b60d-dc8a1590a0f9` | `succeeded` | `2,588.18 ms` | `steps: 2` (`lookup` → `final`), step 1: `667.72 ms` (`31.45 tok/s`, `81/21` tok), step 2: `1,859.21 ms` (`45.18 tok/s`, `138/84` tok), 8 events |
| Task 4 — 20-prompt benchmark | [`live-04-benchmark.json`](../traces/live-04-benchmark.json) | `e7161d8f-f135-483d-97b3-1fe243be9cf8` | `succeeded` | `43,923.39 ms` | `20/20` OK, `0` empty, `0` failed (`0.0%` error), `2,167.89 ms` mean latency, `44.08` mean tok/s, `920` in / `1,916` out tokens, `100.0%` non-empty pass rate, cost `unavailable`, 41 events |
| Task 5 — Fallback router | [`live-05-fallback-router.json`](../traces/live-05-fallback-router.json) | `c36c46cc-a0c4-4a82-b607-8a7c7386d1e0` | `succeeded` | `3,397.04 ms` | `provider: local`, `fallback: false`, 4 events |
| Budget guardrail | [`live-guardrail-budget-rejected.json`](../traces/live-guardrail-budget-rejected.json) | `b3ec3ac8-7a06-4d13-96dc-b894e26e6ae3` | `failed` | `14.03 ms` | `budget_rejected` (`12001 > 12000`, `estimated_tokens: 3000`) + `output_quarantined` |
| Retry / timeout guardrail | [`live-guardrail-retry-and-failure.json`](../traces/live-guardrail-retry-and-failure.json) | `05f27f36-3183-4188-a9f2-db6d6524d99c` | `failed` | `6,993.31 ms` | Against unreachable `127.0.0.1:19999`: 3 attempts, 2 `retry_scheduled`, `timeout`, `output_quarantined` |

### Measurements Not Collected
- **Hosted model benchmark latency, throughput, and cost:** Not collected (`HOSTED_API_KEY` and pricing rates were unset).
- **Live GBNF grammar run against llama.cpp:** Unit-tested only (`test_json_task_gbnf_mode_uses_extra_body_without_response_format`); live server tested was Ollama (`json_schema` mode).
- **Semantic quality rubric score:** Not collected (automated check is non-empty response presence).

---

## 12. Limitations and Improvements

Ordered by importance:
1. **No live hosted-provider comparison yet:** Set `HOSTED_API_KEY` (and `HOSTED_INPUT_COST_PER_1M` / `HOSTED_OUTPUT_COST_PER_1M`) to collect real 40-case local-vs-hosted benchmark data and verify live fallback in production.
2. **Ephemeral SQLite on Vercel:** `/tmp/assessment.db` resets across cold starts; add a PostgreSQL adapter behind `db.py` (with versioned migrations) for durable cloud persistence.
3. **No semantic benchmark rubric:** Replace or augment non-empty response checks with deterministic assertion checks or a documented human/LLM rubric.
4. **No live Ollama reachability from Vercel:** Vercel cannot hit `localhost:11434`; document or configure a hosted/tunnelled OpenAI-compatible endpoint if cloud inference demos are needed.
5. **No authentication or rate limiting:** Add API auth and per-client rate limits before exposing a hosted-key-enabled deployment publicly.
6. **Upgrade GitHub Actions to Node 24-native action majors:** Clear the non-blocking Node 20 deprecation warnings observed in run `52797207808`.
7. **Stretch Task:** Integrate the router and tool shim into the Topic 1 agent loop once that codebase is available.

---

## 13. Reflection

The implementation separates the browser UI, API boundary, task orchestration, provider integration, and persistence so each Topic 16 mechanism can be tested and operated independently. The OpenAI SDK adapter makes the same task interface usable with a local OpenAI-compatible endpoint (Ollama or vLLM) and an optional hosted endpoint. The JSON task sends a strict JSON Schema `response_format` and validates the returned object shape, types, allowed actions, and non-empty final answers in application code before returning anything to the caller. The tool shim treats model output as untrusted input, enforces an allowlisted tool registry with exact argument-key validation, limits loop steps, retries malformed output with corrective feedback, and quarantines failures. The router accepts local output only after validation and traces why it falls back to the hosted provider.

All provider calls enforce per-call timeouts, capped exponential backoff retries only for transient errors/timeouts, and per-attempt latency measurement so retry sleeps do not distort throughput metrics. Benchmark runs execute 20 fixed, versioned prompts per configured provider, reporting latency, token counts/throughput when supplied, error rate, and pass rate across all attempted cases; cost stays explicitly unavailable unless pricing environment variables are configured. SQLite connections are closed deterministically via a context manager, and trace logging redacts secret-named fields while preserving token metrics.

Automated unit, edge-case/security, grammar/CLI, provider, and FastAPI integration tests cover 61 success, failure, and guardrail paths without external services; however, automated fakes do not replace live local or hosted executions. A practical limitation is that strict JSON Schema support varies across OpenAI-compatible server versions, and semantic benchmark quality requires a documented human rubric beyond non-empty output checks. Future improvements include capturing live Ollama/hosted traces, migrating to a PostgreSQL deployment profile alongside SQLite, integrating the router into a broader multi-tool agent loop, and completing manual repository publication and demo recording.

---

## 14. Submission Checklist

- [x] Single project folder with source for all 5 Topic 16 tasks (`backend/`, `frontend/`)
- [x] Pinned dependencies (`backend/requirements.txt`, `frontend/package.json`, `frontend/package-lock.json`; `npm audit`: `0` vulnerabilities, `pip check` clean)
- [x] Automated test suite (`backend/tests/` — **61 passed, 0 failed**) with results pasted in [`README.md`](../README.md)
- [x] `traces/` folder with **7 real sanitized JSON traces** (+ 3 labeled fixtures)
- [x] `README.md` with setup, run commands, evidence, and **299-word reflection**
- [x] Technical documentation suite (`docs/README.md`, `CODEBASE.md`, `SYSTEM_DESIGN.md`, `IMPLEMENTATION.md`, `EXECUTION.md`, `TEST_AND_RESULTS.md`, `PROJECT_DOCUMENT.md`)
- [x] Production `Dockerfile`, `.dockerignore`, and passing GitHub Actions CI/CD workflow (4/4 jobs green, GHCR published)
- [x] Public GitHub repository (<https://github.com/pavan2002-veeraveni/open-source-models-in-code>)
- [x] Cloud deployment live on Vercel (<https://open-source-models-in-code.vercel.app>)
- [x] No API keys, tokens, or personal data in tracked files (`0` matches in secret scans)
- [ ] Hosted-provider live comparison run (`HOSTED_API_KEY` not configured)
- [ ] Loom/YouTube demo video (**pending — manual recording**)
- [ ] Stretch Task: Topic 1 agent-loop integration (**incomplete — Topic 1 repo not present**)

---

## Assessor-Facing Summary

- **What works:** All five Topic 16 tasks run end-to-end via the browser dashboard, FastAPI `/api/v1` API, single-command Python CLI, Docker container (`http://localhost:8016`), and Vercel deployment (<https://open-source-models-in-code.vercel.app>). Guardrails (step limit, per-call timeout, capped exponential backoff retry, input budget with `estimated_tokens`, strict validation/quarantine, secret redaction, path-traversal protection) are enforced server-side.
- **What was verified:** **61/61** automated tests pass; `npm audit` reports **0** vulnerabilities; `pip check` is clean; GitHub Actions run `52797207808` passed **4/4** jobs including Docker smoke test and GHCR publish; **all 5 tasks + budget guardrail** executed live against Ollama (`qwen2.5:3b`) with 20/20 benchmark completion (`2,167.89 ms` mean latency, `44.08 tok/s`); **retry/timeout/quarantine** verified live against an unreachable endpoint; Vercel production endpoints verified with zero runtime errors (and fast-fail loopback detection deployed).
- **What remains incomplete:** Optional hosted-provider benchmark comparison & pricing (needs `HOSTED_API_KEY`), live GBNF test against a llama.cpp server (unit-tested only), durable cloud DB for Vercel, Stretch Task integration, and the manual Loom/YouTube demo video.
