# System Design & Architecture

## High-Level Architecture

The application separates browser presentation, HTTP boundary validation, task orchestration, OpenAI-compatible model adapters, and relational persistence. In local development, Vite (`:5173`) and FastAPI (`:8000`) run separately; in the production Docker image, FastAPI serves both `/api/v1/*` and the compiled React SPA on a single port (`:8000`).

```mermaid
flowchart LR
  U[User] --> UI[React Dashboard]
  UI --> API[FastAPI API /api/v1]
  API --> V[Input and Budget Validation]
  V --> S[Task Services]
  S --> P[ModelProvider Adapter]
  P --> L[Local Ollama or vLLM]
  P --> H[Hosted OpenAI-Compatible API]
  S --> X[Strict Output Validation]
  X -->|invalid or error| R[Fallback Router]
  R --> H
  X -->|pass| DB[(SQLite: runs, traces, benchmark_cases)]
  R -->|quarantined fail| DB
  S --> DB
  DB --> UI
```

## Single-Container Deployment Architecture

```mermaid
flowchart TB
  Browser[Browser Client] -->|HTTP :8000| Container["Docker Container (non-root appuser, uid 10001)"]
  subgraph Container
    Uvicorn["uvicorn app.main:app (PID 1)"]
    Static["/app/static (built React SPA)"]
    API["FastAPI /api/v1/*"]
    Uvicorn --> Static
    Uvicorn --> API
  end
  API --> Vol[("Docker Volume /app/data/assessment.db")]
  API -->|host.docker.internal:11434/v1| Ollama[External Ollama / vLLM]
  API -.->|Optional HOSTED_API_KEY| Hosted[Hosted Provider API]
```

## CI/CD Pipeline Design

Defined in `.github/workflows/ci-cd.yml`:

```mermaid
flowchart LR
  Trigger["push (main, v*.*.*), PR (main), workflow_dispatch"] --> BE["backend-ci (Python 3.12: compileall, migration SQL, pytest)"]
  Trigger --> FE["frontend-ci (Node 22: npm ci, tsc --noEmit, vite build)"]
  BE --> Docker["docker-build-and-smoke (Buildx + live container HTTP & DB checks)"]
  FE --> Docker
  Docker -->|main or v*.*.* tag only| Publish["publish (push to ghcr.io + step summary)"]
```

## API Contract (`/api/v1`)

| Method | Path | Request Body | Success Response | Error Behavior |
| --- | --- | --- | --- | --- |
| `GET` | `/api/v1/health` | — | `{"status":"ok","providers":{"local":{...},"hosted":{...}}}` (no secret values) | — |
| `GET` | `/api/v1/tasks` | — | Array of 5 task descriptors (`id`, `name`, `description`) | — |
| `POST` | `/api/v1/tasks/local-serving/run` | `{"goal": "..."}` | `{run_id, status, result, error, duration_ms}` | `422` if `goal` empty (`min_length=1`); `200` with `status:"failed"` on budget/provider/validation error |
| `POST` | `/api/v1/tasks/json/run` | `{"goal": "..."}` | `{run_id, status, result, error, duration_ms}` | Same as above; invalid JSON is quarantined and traced |
| `POST` | `/api/v1/tasks/tools/run` | `{"goal": "..."}` | `{run_id, status, result, error, duration_ms}` | Same as above; step cap/parser/arg violations are quarantined |
| `POST` | `/api/v1/tasks/router/run` | `{"goal": "..."}` | `{run_id, status, result, error, duration_ms}` | Same as above; falls back to hosted only when configured |
| `POST` | `/api/v1/benchmarks/run` | — | `{run_id, status, result: {benchmark_version, prompt_count, providers, comparison_complete, cases, summary, quality_rubric}, error, duration_ms}` | Individual case failures are recorded in `cases` and reflected in `error_rate` / `quality_pass_rate` |
| `GET` | `/api/v1/runs/{run_id}` | — | `{id, task, status, created_at, duration_ms, result, error}` | `404 Run not found` |
| `GET` | `/api/v1/runs/{run_id}/traces` | — | Ordered list of `{timestamp, event, details}` | `404 Run not found` |
| `GET` | `/{full_path}` (Docker only) | — | Static file from `STATIC_DIR` or SPA `index.html` | `404` for unmatched `/api/*`; path-traversal attempts blocked |

## Persistence Schema (`backend/migrations/001_init.sql`)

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

Indexes created by `db.init_db()`:
- `traces_run_id_idx` on `traces(run_id)`
- `benchmark_run_id_idx` on `benchmark_cases(run_id)`

## Guardrails Design

| Guardrail | Mechanism | Enforcement Point | Trace Event(s) |
| --- | --- | --- | --- |
| **Step limit** | `MAX_STEPS` (default `4`) caps loop iterations in `tools_task` | `backend/app/tasks.py` | `step_started`, `step_limit_reached` |
| **Timeout** | `REQUEST_TIMEOUT_SECONDS` (default `30`) passed to `OpenAI(..., timeout=...)` | `backend/app/providers.py` | `provider_call_started`, `timeout` |
| **Retry backoff** | Up to `MAX_RETRIES` (default `2`) with capped exponential backoff `min(2**attempt + jitter, 4)` only for transient errors (`APITimeoutError`, `APIConnectionError`, `RateLimitError`, `InternalServerError`, `TimeoutError`, `ConnectionError`, HTTP 429/5xx) | `backend/app/providers.py` | `retry_scheduled` |
| **Input budget** | `MAX_INPUT_CHARS` (default `12000`) enforced server-side before provider calls; `Goal` accepts up to `100000` so budget rejections are traced | `backend/app/tasks.py`, `backend/app/main.py` | `budget_rejected`, `input_rejected` |
| **Strict validation** | Raw `json.loads`, exact key set `{"action","args","answer"}`, action enum, type checks, non-empty `final` answer, exact tool arg key `{"query"}` (`<=500` chars), non-empty local serving output | `backend/app/tasks.py` | `output_validated`, `output_quarantined`, `parser_retry` |
| **Secret hygiene** | Keys read only from env vars; `ready()` returns only boolean `configured`; `db.trace()` drops keys matching `key`, `secret`, `password`, `authorization`, `credential` while preserving token metrics | `backend/app/config.py`, `backend/app/providers.py`, `backend/app/db.py` | Tested via redaction & regex source scan |

## Key Design Decisions & Limitations

- **Single OpenAI-compatible adapter**: Avoids duplicating task logic across Ollama, vLLM, and hosted providers; `max_retries=0` is passed to the OpenAI SDK so every retry is visible in SQLite traces.
- **Per-attempt latency tracking**: `latency_ms` and `tokens_per_second` measure the individual attempt that succeeded (separate from `total_elapsed_ms`), preventing retry sleeps from corrupting throughput metrics.
- **Honest measurement**: `quality_pass_rate` uses all attempted prompts as the denominator. Non-empty response checking is explicitly documented as a basic indicator, not a semantic rubric. Hosted cost remains `unavailable` unless explicit per-1M pricing env vars are set.
- **SQLite with clear migration path**: Lightweight zero-config local persistence using a context-managed connection (`commit`/`rollback`/`close`). PostgreSQL can replace SQLite behind `db.py` as a future deployment profile.
