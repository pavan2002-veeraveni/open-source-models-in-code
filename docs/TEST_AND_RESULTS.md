# Testing & Quality Audit Results

## QA Strategy

Testing combines three layers with zero dependency on live external model endpoints (mock providers are used strictly inside `backend/tests/` for isolation; production code always uses real OpenAI SDK calls):

1. **Unit & guardrail tests** (`backend/tests/test_tasks.py` — 28 tests): Every Task 1–5 success/failure path, schema rejections, tool retries & step caps, benchmark statistics, router fallbacks, input budget, redaction, and source secret scan.
2. **Provider adapter tests** (`backend/tests/test_providers.py` — 5 tests): Unconfigured/whitespace keys, transient backoff retry, retry cap + `timeout` trace on `TimeoutError()`, no retry on non-transient errors, and missing usage fields.
3. **HTTP integration tests** (`backend/tests/test_api.py` — 8 tests): FastAPI `TestClient` against all `/api/v1/*` routes, SQLite persistence, trace retrieval, `404`/`422` handling, and traced `budget_rejected` on oversized HTTP requests.
4. **Build, container & CI checks**: `compileall`, SQLite DDL check, `tsc --noEmit`, `vite build`, regex secret scan, workflow YAML DAG validation, `docker build`, and live container runtime smoke test.

## Defects Found & Fixed During Senior QA Audit

| # | Area | Defect Found | Fix |
| --- | --- | --- | --- |
| 1 | Measurement (`tasks.py`) | `round(info.get("tokens_per_second", 0), 2)` crashed with `TypeError` when `tokens_per_second` was `None`, turning valid benchmark cases into `failed`. | Safe numeric type check preserving `None`. |
| 2 | Measurement (`tasks.py`) | `quality_pass_rate` used only `status == "ok"` as denominator (e.g., 1 ok / 19 failed reported `1.0`). | Computed `quality_pass_rate` and `error_rate` over all attempted cases; added `attempted`, `empty_count`, `failed_count`, `mean_tokens_per_second`, token totals, `benchmark_version`, and optional env-rate cost. |
| 3 | Latency (`providers.py`) | `latency_ms` and `tokens_per_second` included failed retry attempts and backoff sleep time. | Measured per-attempt `latency_ms` separately from `total_elapsed_ms`. |
| 4 | Error handling (`providers.py`) | Timeout/transient checks used only `str(exc)` (missed empty `TimeoutError()` and risked retrying non-transient errors). | Used OpenAI SDK exception types, built-in `TimeoutError`/`ConnectionError`, HTTP `status_code`, and class name checks. |
| 5 | Tool shim (`tasks.py`) | `parser_retry` resent identical messages without corrective feedback; missed exact arg-key check and `output_validated`/`output_quarantined` traces. | Appends corrective JSON feedback, checks `set(args) == {"query"}` and `tool_name not in TOOLS`, and emits validation/quarantine traces. |
| 6 | Validation (`tasks.py`) | `parse_object` accepted empty `answer` on `action: "final"`; `local_serving` accepted whitespace output; empty input wasn't traced. | Rejects empty `final` answers and empty local responses; traces `input_rejected`, `output_validated`, `output_quarantined`. |
| 7 | Default binding (`tasks.py`) | `json_task(..., provider=local)` and `tools_task(..., provider=local)` bound `local` at import time (caught by `test_api.py`). | Changed to `provider: ModelProvider | None = None` with dynamic `active_provider = provider or local`. |
| 8 | Budget trace (`main.py`) | `Goal.goal` capped at `12000`, so oversized HTTP payloads returned untraced `422` before `validate_input()`. | Raised DoS cap to `100000` so inputs above `MAX_INPUT_CHARS` (12,000) produce traced `budget_rejected` failures. |
| 9 | Persistence (`db.py`) | `with connect() as db:` did not close SQLite connections; trace redaction missed `password`, `authorization`, `credential`. | Converted `connect()` to `@contextmanager` with `commit`/`rollback`/`close`; expanded redaction list while preserving token metrics. |
| 10 | Config (`providers.py`) | Whitespace `HOSTED_API_KEY="   "` passed `bool(self.api_key)`. | Uses `bool(self.api_key and self.api_key.strip())`. |
| 11 | Frontend UX (`main.tsx`) | Non-2xx responses rendered as broken result cards; unreachable backend showed `Checking…` forever. | Added `!response.ok` handling in error banner and `healthError` state showing `Unavailable`. |

## Automated Test Inventory (61 Tests)

### `backend/tests/test_edge_cases.py` (13)
- `test_cors_origins_env_parsing`
- `test_spa_static_serving_and_path_traversal_blocked`
- `test_provider_ready_omits_api_key`
- `test_provider_typed_openai_errors_classified_correctly`
- `test_provider_latency_excludes_retry_sleep`
- `test_json_object_mode_sends_json_object_response_format`
- `test_json_schema_does_not_degrade_on_timeout`
- `test_tool_rejects_unallowlisted_tool_and_respects_max_steps_1`
- `test_benchmark_records_empty_responses_honestly`
- `test_router_low_confidence_too_short_and_invalid_hosted_quarantined`
- `test_cli_all_remaining_subcommands_and_failure_exit_code`

- `test_estimate_cost_ignores_invalid_or_negative_env_rates`
- `test_local_loopback_on_vercel_fails_fast_with_clear_reason`

### `backend/tests/test_grammar_and_cli.py` (7)
- `test_gbnf_grammar_contains_required_rules`
- `test_json_task_gbnf_mode_uses_extra_body_without_response_format`
- `test_json_task_degrades_from_json_schema_to_json_object_when_unsupported`
- `test_router_falls_back_on_low_confidence_policy`
- `test_budget_rejected_trace_includes_estimated_tokens`
- `test_benchmark_markdown_table_formatting`
- `test_cli_runs_json_gbnf_and_benchmark`

### `backend/tests/test_api.py` (8)
- `test_health_and_tasks_endpoints`
- `test_all_task_routes_and_trace_retrieval` (parametrized across all 5 routes)
- `test_missing_run_returns_404_and_empty_goal_returns_422`
- `test_oversized_goal_is_traced_as_budget_rejected`

### `backend/tests/test_providers.py` (5)
- `test_unconfigured_and_whitespace_key_rejected`
- `test_transient_error_retries_with_backoff_and_succeeds`
- `test_retry_cap_is_enforced_and_timeout_event_logged`
- `test_non_transient_error_not_retried`
- `test_missing_usage_sets_none_tokens_per_second`

### `backend/tests/test_tasks.py` (28)
- Task 1: `test_local_serving_success_and_failure`, `test_local_serving_rejects_empty_output`
- Task 2: `test_json_success_and_invalid_quarantined`, `test_json_strict_schema_rejects_invalid_shapes` (6 parametrized cases: markdown fences, missing key, extra key, invalid action, wrong type, empty final answer)
- Task 3: `test_tool_success_and_parser_failure`, `test_tool_parser_retry_sends_corrective_feedback`, `test_tool_rejects_invalid_arguments` (4 parametrized cases: missing query, blank query, >500 chars, unexpected key), `test_tool_step_limit_reached`
- Task 4: `test_benchmark_uses_20_prompts`, `test_benchmark_failure_is_recorded`, `test_benchmark_partial_failure_pass_rate_uses_all_attempted`, `test_benchmark_local_and_hosted_with_optional_cost`
- Task 5: `test_router_valid_local_and_unavailable_fallback`, `test_router_falls_back_on_invalid_local_output`, `test_router_falls_back_on_empty_local_answer`, `test_router_fails_cleanly_without_hosted_key`
- Guardrails: `test_input_budget_rejected`, `test_empty_input_rejected_with_trace`, `test_trace_redacts_secrets_and_preserves_token_metrics`, `test_no_hardcoded_secret_patterns_in_source`

## Latest Verified Execution Results

| Verification Check | Actual Result |
| --- | --- |
| `backend/.venv/Scripts/python.exe -m compileall -q app tests` | Exit `0` |
| `backend/.venv/Scripts/pytest.exe -v` | **`61 passed, 1 warning in 8.93s`** (warning is Starlette/AnyIO deprecation inside `TestClient`) |
| SQL migration `backend/migrations/001_init.sql` | `MIGRATION_OK: ['benchmark_cases', 'runs', 'traces']` |
| `frontend/node_modules/.bin/tsc.cmd --noEmit` | Exit `0` (`0` errors) |
| `npm run build` (`tsc -b && vite build`) | Exit `0` (`dist/index.html`, CSS, JS built in `2.83s`) |
| Secret regex scan (`backend/app`, `frontend/src`) | `0` matches |
| `.github/workflows/ci-cd.yml` YAML & DAG check | `WORKFLOW_YAML_OK` (`backend-ci`, `frontend-ci` → `docker-build-and-smoke` → `publish`) |
| `docker build -t open-source-models-assessment:local .` | Exit `0` (`12s` cached rebuild after QA fixes; initial build `58s`, ~239 MiB / `250728913` bytes, `USER=appuser`) |
| Live container smoke test (initial image build) | `/api/v1/health` `200` (no secret leaked), `/api/v1/tasks` count=`5`, SPA `/` `200` (`Open Models Assessment`), missing run `404`, unmatched `/api/*` `404`, `/app/data/assessment.db` created owned by `appuser:appgroup`, `HEALTHCHECK` `200`, PID 1 `uvicorn` |

### Verbatim `pytest` Summary

```text
============================= test session starts =============================
platform win32 -- Python 3.13.15, pytest-8.3.5, pluggy-1.7.0
rootdir: C:\Users\chinn\Downloads\open-source-models-assessment-app\backend
plugins: anyio-4.17.0
collecting ... collected 61 items

tests/test_api.py (8) ............ PASSED
tests/test_edge_cases.py (13) .... PASSED
tests/test_grammar_and_cli.py (7)  PASSED
tests/test_providers.py (5) ...... PASSED
tests/test_tasks.py (28) ......... PASSED

======================== 61 passed, 1 warning in 8.93s ========================
```

## Live Ollama Execution Evidence (`qwen2.5:3b`)

Executed against the live Docker container on `http://localhost:8016` connected to host Ollama (`http://host.docker.internal:11434/v1`, model `qwen2.5:3b`):

| Task / Guardrail | Saved Artifact | Status | Duration | Measured Highlights |
| --- | --- | --- | ---: | --- |
| Task 1 — Local serving | `traces/live-01-local-serving.json` | `succeeded` | `7,017.86 ms` | `latency_ms: 6894.55`, 3 trace events |
| Task 2 — Constrained JSON | `traces/live-02-json.json` | `succeeded` | `5,917.55 ms` | `constraint_mode: json_schema`, validated object |
| Task 3 — Tool calling shim | `traces/live-03-tool-shim.json` | `succeeded` | `2,588.18 ms` | 2 steps (`lookup` → `final`), `31.45` / `45.18 tok/s`, 8 trace events |
| Task 4 — 20-prompt benchmark | `traces/live-04-benchmark.json` | `succeeded` | `43,923.39 ms` | `20/20` OK, `0.0%` error, `2,167.89 ms` mean latency, `44.08 tok/s`, `920` in / `1,916` out tokens, `cost: unavailable` |
| Task 5 — Fallback router | `traces/live-05-fallback-router.json` | `succeeded` | `3,397.04 ms` | `provider: local`, `fallback: false`, 4 trace events |
| Budget guardrail | `traces/live-guardrail-budget-rejected.json` | `failed` | `14.03 ms` | `budget_rejected` (`12,001 > 12,000`, `estimated_tokens: 3000`) + `output_quarantined` |
| Retry/timeout guardrail | `traces/live-guardrail-retry-and-failure.json` | `failed` | — | Live vs unreachable `127.0.0.1:19999`: `retry_scheduled` (×2), `timeout`, `output_quarantined` |

## Known External Notes & Pending Manual Deliverables

- **Hosted comparison**: `HOSTED_API_KEY` / `OPENAI_API_KEY` are unset, so `comparison_complete` is `false` and cost is honestly reported as `unavailable: provider pricing not configured`.
- **Dependency security**: Upgraded `vite` to `6.4.6` (`esbuild@0.25.12`); `npm audit` reports **`0` vulnerabilities**. `pip check` reports **No broken requirements found**.
- **Manual submission items**: Initialize a standalone Git repository in this folder and push to a public GitHub repository; record the Loom/YouTube demo video showcasing the live UI at `http://localhost:8016`, traces, and `pytest` output; optionally implement the Stretch Task (integrating the router into the Topic 1 agent loop).
