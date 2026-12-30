# Open Source Models Assessment Lab

Full stack implementation scaffold for Topic 16: local serving, JSON Schema constrained output, a prompt-based tool shim, a 20-prompt benchmark, and validated local-to-hosted fallback.

## Architecture

React + TypeScript frontend (`frontend/`) calls a FastAPI backend (`backend/`). The backend validates requests, routes to OpenAI-compatible provider adapters, validates model output, persists run/trace/benchmark metadata in SQLite, and serves trace results to the UI. SQLite database is generated at `backend/data/assessment.db`; its schema is also captured in `backend/migrations/001_init.sql`.

```mermaid
flowchart LR
  U[User] --> UI[React dashboard :5173]
  UI --> API[FastAPI API :8000]
  API --> V[Request and budget validation]
  V --> S[Task services]
  S --> P[OpenAI-compatible provider adapter]
  P --> O[Ollama or vLLM]
  P --> H[Hosted provider]
  S --> X[Strict output validation]
  X -->|local invalid or error| H
  S --> DB[(SQLite runs, traces, metrics)]
  X --> DB
  DB --> UI
```

## Setup

1. Install Python 3.10+ and Node.js 18+.
2. Start Ollama and fetch the configured model (default `qwen2.5:7b-instruct`):

   ```powershell
   ollama pull qwen2.5:7b-instruct
   ollama serve
   ```

3. In `backend/`, create `.env` from `.env.example`, edit model/endpoint settings as needed, then install and start the API:

   ```powershell
   cd backend
   Copy-Item .env.example .env
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   uvicorn app.main:app --reload
   ```

4. In another terminal, start the frontend:

   ```powershell
   cd frontend
   npm install
   npm run dev
   ```

   Open http://localhost:5173. API docs are at http://localhost:8000/docs.

To enable hosted fallback and comparison, set `HOSTED_API_KEY` in the backend environment. Keys are read only by the backend and are not returned by health checks. Without it, local tasks remain available and the hosted comparison is marked incomplete.

## Run each assessment task

Use the dashboard or POST JSON `{"goal":"..."}` to the routes below. Each endpoint returns a `run_id`; trace events are at `/api/v1/runs/{run_id}/traces`.

| Task | Route |
| --- | --- |
| Local serving | `POST /api/v1/tasks/local-serving/run` |
| JSON Schema constrained output | `POST /api/v1/tasks/json/run` |
| Tool calling shim | `POST /api/v1/tasks/tools/run` |
| 20-prompt benchmark | `POST /api/v1/benchmarks/run` |
| Fallback router | `POST /api/v1/tasks/router/run` |

Single command to run a task from the backend is available through the API or UI; start the app once using the commands above. The backend's provider timeout, retry cap, input budget, and loop cap are configured with environment variables.

## Tests and verification evidence

From `backend/`:

```powershell
.\.venv\Scripts\pytest.exe -v
```

Latest actual terminal result (uses fake providers strictly for test isolation; zero live model calls):

```text
============================= test session starts =============================
platform win32 -- Python 3.13.15, pytest-8.3.5, pluggy-1.7.0 -- C:\Users\chinn\Downloads\open-source-models-assessment-app\backend\.venv\Scripts\python.exe
collected 60 items

tests/test_api.py (8 passed)
tests/test_edge_cases.py (12 passed)
tests/test_grammar_and_cli.py (7 passed)
tests/test_providers.py (5 passed)
tests/test_tasks.py (28 passed)

======================== 60 passed, 1 warning in 8.52s ========================
```

Single-command CLI runner for all 5 tasks (from `backend/`):

```powershell
.\.venv\Scripts\python.exe -m app.cli local-serving --goal "Explain local inference in one sentence."
.\.venv\Scripts\python.exe -m app.cli json --goal "Summarize quantization." --constraint-mode gbnf
.\.venv\Scripts\python.exe -m app.cli tool-shim --goal "Look up qwen2.5 quantization details."
.\.venv\Scripts\python.exe -m app.cli benchmark
.\.venv\Scripts\python.exe -m app.cli router --goal "Return a concise JSON answer about vLLM."
```

Secret hygiene scan (`backend/app`, `frontend/src`):

```powershell
Get-ChildItem -Path backend\app,frontend\src -Recurse -File | Select-String -Pattern 'sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|xoxb-[A-Za-z0-9-]{20,}' | Measure-Object | Select-Object -ExpandProperty Count
# Output: 0
```

Frontend typecheck and production build (`frontend/`): `tsc --noEmit` passed (`0` errors) and `vite build` succeeded (`dist/` built in 2.83s).

### Single-container Docker & CI/CD

Build and run both backend and built React SPA from one container:

```powershell
docker build -t open-source-models-assessment:local .
docker run --rm -p 8000:8000 -v assessment_data:/app/data `
  -e LOCAL_BASE_URL=http://host.docker.internal:11434/v1 `
  open-source-models-assessment:local
```

Optional pricing rates for hosted benchmark cost calculation (left unset by default, so cost is reported honestly as unavailable): `HOSTED_INPUT_COST_PER_1M`, `HOSTED_OUTPUT_COST_PER_1M`. CI/CD is defined in `.github/workflows/ci-cd.yml` (backend checks/pytest, frontend typecheck/build, Docker build + live smoke test, GHCR publish on `main`/tags).

Tests exercise success and failure cases without requiring a running model. They use provider fakes only for test isolation; the application uses real OpenAI SDK calls.

### Live Ollama Execution Evidence (`qwen2.5:3b` via Docker → `host.docker.internal:11434/v1`)

All 5 tasks and the budget guardrail were executed live against Ollama (`qwen2.5:3b`) and saved as sanitized JSON artifacts under `traces/`:

| Task / Guardrail | Artifact | Run ID | Status | Duration | Key Result |
| --- | --- | --- | --- | ---: | --- |
| Task 1 — Local serving | `traces/live-01-local-serving.json` | `fe088eec-99c8-44e3-9153-f9596efc5f88` | `succeeded` | `7,017.86 ms` | Valid local answer (`latency_ms: 6894.55`) |
| Task 2 — Constrained JSON | `traces/live-02-json.json` | `2caf260e-27f7-46c9-9c63-0800fb219d99` | `succeeded` | `5,917.55 ms` | Strict validated JSON (`constraint_mode: json_schema`) |
| Task 3 — Tool calling shim | `traces/live-03-tool-shim.json` | `9bc84e2d-e28e-41f2-b60d-dc8a1590a0f9` | `succeeded` | `2,588.18 ms` | 2-step `lookup` → `final` (`8` trace events, `31.45` / `45.18 tok/s`) |
| Task 4 — 20-prompt benchmark | `traces/live-04-benchmark.json` | `e7161d8f-f135-483d-97b3-1fe243be9cf8` | `succeeded` | `43,923.39 ms` | `20/20` OK, `0.0%` err, `2,167.89 ms` mean latency, `44.08 tok/s`, `920/1,916` tokens, cost `unavailable` |
| Task 5 — Fallback router | `traces/live-05-fallback-router.json` | `c36c46cc-a0c4-4a82-b607-8a7c7386d1e0` | `succeeded` | `3,397.04 ms` | `provider: local`, `fallback: false` |
| Budget guardrail | `traces/live-guardrail-budget-rejected.json` | `b3ec3ac8-7a06-4d13-96dc-b894e26e6ae3` | `failed` | `14.03 ms` | `budget_rejected` (`12,001 > 12,000`, `estimated_tokens: 3000`) + `output_quarantined` |
| Retry/timeout guardrail | `traces/live-guardrail-retry-and-failure.json` | live CLI vs unreachable `127.0.0.1:19999` | `failed` | — | `retry_scheduled` (×2), `timeout`, `output_quarantined` |

> Hosted comparison (`HOSTED_API_KEY`) and pricing rates were not set, so `comparison_complete` is `false` and cost is reported honestly as `unavailable: provider pricing not configured`.

## Guardrails and measurement

- Input limit defaults to 12,000 characters and is checked server-side.
- Provider calls have a timeout and at most two exponential backoff retries for recognized transient failures.
- Tool loop defaults to four steps; tools are allowlisted and arguments are checked.
- JSON responses are parsed and validated before success is returned. Invalid results are recorded as quarantined failures.
- Trace records omit key/secret-named fields and do not store raw prompts in provider call events.
- Benchmark runs 20 prompts per configured provider and measures latency, token counts/throughput when returned, and non-empty response rate. Cost is unavailable because no pricing table is configured. The non-empty response test is a basic quality indicator, not a semantic quality score; reviewers should inspect outputs.

## Assessment evidence and demo checklist

1. Show provider readiness and the local endpoint in the dashboard.
2. Run each task, open its result and trace, then show invalid input/parser failure behavior.
3. Run the benchmark and explain missing hosted data or cost fields honestly.
4. Run `pytest -q` and capture the actual terminal result.
5. Show README setup, the migration, tests, and sanitized traces.
6. Publish a repository or video only after an authorized manual publishing step; this workspace does not claim that either has been published.

## Reflection

The implementation separates the browser UI, API boundary, task orchestration, provider integration, and persistence so each Topic 16 mechanism can be tested and operated independently. The OpenAI SDK adapter makes the same task interface usable with a local OpenAI-compatible endpoint (Ollama or vLLM) and an optional hosted endpoint. The JSON task sends a strict JSON Schema `response_format` and validates the returned object shape, types, allowed actions, and non-empty final answers in application code before returning anything to the caller. The tool shim treats model output as untrusted input, enforces an allowlisted tool registry with exact argument-key validation, limits loop steps, retries malformed output with corrective feedback, and quarantines failures. The router accepts local output only after validation and traces why it falls back to the hosted provider.

All provider calls enforce per-call timeouts, capped exponential backoff retries only for transient errors/timeouts, and per-attempt latency measurement so retry sleeps do not distort throughput metrics. Benchmark runs execute 20 fixed, versioned prompts per configured provider, reporting latency, token counts/throughput when supplied, error rate, and pass rate across all attempted cases; cost stays explicitly unavailable unless pricing environment variables are configured. SQLite connections are closed deterministically via a context manager, and trace logging redacts secret-named fields while preserving token metrics.

Automated unit, edge-case/security, grammar/CLI, provider, and FastAPI integration tests cover 60 success, failure, and guardrail paths without external services; however, automated fakes do not replace live local or hosted executions. A practical limitation is that strict JSON Schema support varies across OpenAI-compatible server versions, and semantic benchmark quality requires a documented human rubric beyond non-empty output checks. Future improvements include capturing live Ollama/hosted traces, migrating to a PostgreSQL deployment profile alongside SQLite, integrating the router into a broader multi-tool agent loop, and completing manual repository publication and demo recording.

## Workflow pipeline

Repository discovery → configure local and optional hosted provider → validate input and budget → execute a bounded task → parse/schema validate → retry transient failures or route fallback → persist run, metrics, and structured traces → display evidence → run tests and capture real execution output.
