# Implementation Guide

## 1. Provider Adapter (`backend/app/providers.py`)

`ModelProvider` encapsulates all OpenAI-compatible inference calls:

- **`configured` property**: Checks `bool(self.api_key and self.api_key.strip())`, preventing whitespace-only env values from looking configured.
- **SDK configuration**: Instantiates `OpenAI(base_url=..., api_key=..., timeout=settings.timeout_seconds, max_retries=0)` so all retry policy and telemetry are owned by the application.
- **Per-attempt loop**: Runs `range(settings.max_retries + 1)`:
  - Records `attempt_started = time.perf_counter()` inside the loop so `latency_ms` and `tokens_per_second` reflect only the successful call, alongside `total_elapsed_ms` for full call duration.
  - Extracts `prompt_tokens`, `completion_tokens`, and computes `tokens_per_second = output_tokens / (elapsed_ms / 1000)` when available (otherwise `None`).
  - On exception, classifies timeout (`_is_timeout_error`) and transient failure (`_is_transient_error`) via OpenAI SDK exception classes, built-in `TimeoutError`/`ConnectionError`, HTTP status codes (`429`, `500`, `502`, `503`, `504`), and message fallbacks.
  - Retries only transient errors while `attempt < settings.max_retries` with jittered exponential backoff (`min(2 ** attempt + random.random() * 0.2, 4)`), emitting `retry_scheduled`.
  - On final failure, logs `timeout` or `provider_call_failed` and raises `ProviderError` without leaking provider credentials or raw prompts.

## 2. Assessment Tasks (`backend/app/tasks.py`)

All five tasks share `start()`, `finish()`, `validate_input()`, and `parse_object()` helpers.

### Strict Object Schema (`SCHEMA` & `parse_object`)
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
`parse_object(raw)` enforces:
1. Valid raw JSON (rejects markdown code fences and prose).
2. Exact key set `{"action", "args", "answer"}` (no missing or extra keys).
3. Valid types (`action` in `{"final", "lookup"}`, `args` is `dict`, `answer` is `str`).
4. Non-empty `answer.strip()` when `action == "final"`.

> **Dynamic provider binding**: Both `json_task` and `tools_task` accept `provider: ModelProvider | None = None` and resolve `active_provider = provider or local` inside the function body (avoiding Python's import-time default argument binding bug).

### Task 1 — Local Serving (`local_serving`)
Validates input budget/non-emptiness, calls `local.complete(...)`, verifies the returned text is non-empty, emits `output_validated`, and returns `{answer, provider, model, latency_ms}`. Any error or empty output emits `output_quarantined` and returns `status: "failed"`.

### Task 2 — Constrained JSON (`json_task`)
Sends `response_format: {"type": "json_schema", "json_schema": {"name": "task_output", "strict": True, "schema": SCHEMA}}` plus a concise system instruction, then re-validates the response with `parse_object()`. Invalid outputs are quarantined (`output_quarantined`).

> Note: Native strict JSON Schema support varies by local server version (Ollama/vLLM), which is why application-side validation always runs before returning output.

### Task 3 — Tool Calling Shim (`tools_task`)
Uses a prompt-based JSON protocol (`lookup` or `final`) with an allowlisted registry (`TOOLS = {"lookup": ...}`):
- Bounded to `settings.max_steps` iterations (`step_started`).
- On malformed output before the retry cap (`min(2, max_steps)`), emits `parser_retry` and appends **corrective assistant/user feedback messages** instructing the model to emit raw JSON.
- On `lookup`, checks `tool_name in TOOLS`, exact arg key match `set(args) == {"query"}`, non-empty `str`, and `len(query) <= 500`, emits `tool_executed`, and feeds the safe local lookup result back into the conversation.
- On `final`, emits `output_validated` and returns `{answer, steps, provider}`.
- Exhausting `max_steps` emits `step_limit_reached` and `output_quarantined`.

### Task 4 — 20-Prompt Benchmark (`benchmark`)
Executes 20 fixed prompts (`PROMPTS`, `BENCHMARK_VERSION = "1.0"`) against `local`, and also `hosted` when `hosted.configured` is `True` (up to 40 total cases). Each case is persisted to `benchmark_cases`.
- Safely handles `tokens_per_second=None` without raising `TypeError`.
- Calculates per-provider summary metrics across **all attempted cases**: `attempted`, `count` (`ok`), `empty_count`, `failed_count`, `error_rate`, `mean_latency_ms`, `mean_tokens_per_second`, `total_input_tokens`, `total_output_tokens`, `quality_pass_rate`, `total_cost_usd`, and `cost`.
- Estimates hosted cost only when both `HOSTED_INPUT_COST_PER_1M` and `HOSTED_OUTPUT_COST_PER_1M` are configured; otherwise marks cost explicitly unavailable.
- Emits `benchmark_completed`.

### Task 5 — Fallback Router (`router_task`)
1. Calls `local` with strict JSON Schema `response_format` and validates with `parse_object()`.
2. On success, emits `local_validation_passed` and `output_validated`, returning `provider: "local", fallback: False`.
3. On any local error or validation failure (including empty `final` answer), emits `fallback_triggered` with the exception class name.
4. If `hosted.configured` is `False`, raises `ProviderError` cleanly and quarantines the run.
5. Otherwise calls `hosted`, validates again with `parse_object()`, emits `output_validated`, and returns `provider: "hosted", fallback: True`. Invalid hosted output is quarantined.

## 3. Persistence & Redaction (`backend/app/db.py`)

- `connect()` is a `@contextmanager` that always calls `commit()` on success, `rollback()` on exception, and `close()` in `finally:` so SQLite file descriptors never leak.
- `trace()` strips any field whose lowercase key contains `key`, `secret`, `password`, `authorization`, or `credential` while preserving token metrics (`input_tokens`, `output_tokens`, `tokens_per_second`).

## 4. API & Optional SPA Serving (`backend/app/main.py`)

- `lifespan` initializes SQLite tables and indexes at startup.
- `CORS_ORIGINS` env var configures allowed browser origins (defaults to localhost `:5173`).
- `Goal.goal` allows up to `100000` chars at the Pydantic layer so payloads exceeding `MAX_INPUT_CHARS` (`12000`) hit `validate_input()` and record a `budget_rejected` trace.
- When `STATIC_DIR/index.html` exists (as in Docker), FastAPI mounts `/assets` and serves the built SPA with `candidate.resolve().is_relative_to(_static_root)` path-traversal protection and strict `404` responses for unmatched `/api/*` paths.

## 5. Frontend Dashboard (`frontend/src/main.tsx`)

- Uses `VITE_API_BASE_URL` (defaults to `http://localhost:8000/api/v1` in dev and `/api/v1` in production builds).
- Checks `response.ok` on task submissions so HTTP `422`/`500` errors render in the alert banner instead of a broken result card.
- Tracks `healthError` so an unreachable backend renders `Unavailable` instead of `Checking…`.
- Renders task navigation, provider readiness cards, 12,000-char prompt counter, result JSON, benchmark comparison table, and copyable structured trace stream.

## 6. Containerization & CI/CD

- **[Dockerfile](../Dockerfile)**:
  1. `frontend-builder` (`node:22-alpine`): `npm ci --no-audit --no-fund`, builds Vite bundle with `VITE_API_BASE_URL=/api/v1`.
  2. `python-builder` (`python:3.12-slim`): creates `/opt/venv` and installs pinned `backend/requirements.txt`.
  3. `runtime` (`python:3.12-slim`): creates non-root `appuser` (`uid=10001`), copies `/opt/venv`, `backend/app`, `backend/migrations`, and built SPA to `/app/static`, declares `VOLUME ["/app/data"]`, runs `uvicorn` via `exec` as PID 1, and configures a stdlib `HEALTHCHECK` against `/api/v1/health`.
- **[.github/workflows/ci-cd.yml](../.github/workflows/ci-cd.yml)**:
  - `backend-ci`: `compileall`, SQLite migration check, `pytest -v --junitxml=pytest-report.xml`, uploads report artifact.
  - `frontend-ci`: `npm ci`, `npx tsc --noEmit`, `npm run build`, uploads `frontend/dist`.
  - `docker-build-and-smoke`: builds with Buildx + GHA cache, runs container with mounted volume, checks `/api/v1/health` (no `api_key` leak), `/api/v1/tasks` (5 tasks), SPA `/`, `404` routes, and SQLite DB creation; cleans up with `sudo rm -rf` fallback for the `uid=10001` volume dir.
  - `publish`: pushes tagged images + OCI labels to `ghcr.io` on `main` and `v*.*.*` tags using `GITHUB_TOKEN`, writing digest and tags to `$GITHUB_STEP_SUMMARY`.
