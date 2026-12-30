# Open Source Models Assessment — Documentation

Complete technical documentation for the **Topic 16 — Implement Open Source Models in Code** full-stack application (FastAPI + React/TypeScript/Vite + SQLite + Docker + GitHub Actions CI/CD).

## Contents

| Document | Purpose |
| --- | --- |
| [PROJECT_DOCUMENT.md](./PROJECT_DOCUMENT.md) | Complete end-to-end assessor-ready project document (planning through implementation, execution, testing, results, and checklist) |
| [CODEBASE.md](./CODEBASE.md) | Annotated directory tree, module responsibilities, pinned dependencies, and environment variable reference |
| [SYSTEM_DESIGN.md](./SYSTEM_DESIGN.md) | Architecture diagrams, API contract, SQLite schema, guardrails design, and CI/CD pipeline design |
| [IMPLEMENTATION.md](./IMPLEMENTATION.md) | Walkthrough of all 5 assessment tasks, provider adapter, tracing/persistence, frontend UI, Docker, and CI/CD |
| [EXECUTION.md](./EXECUTION.md) | Local dev setup, Docker run commands, task API commands, trace capture, and troubleshooting |
| [TEST_AND_RESULTS.md](./TEST_AND_RESULTS.md) | QA strategy, full 41-test inventory, 11 bugs found & fixed, verified outputs, and honest status matrix |

## Topic 16 Requirement-to-Code Map

| Requirement | Implementation | API Route | Automated Tests |
| --- | --- | --- | --- |
| **Task 1 — Local serving** | `backend/app/tasks.py` (`local_serving`), `backend/app/providers.py` (`ModelProvider`) | `POST /api/v1/tasks/local-serving/run` | `test_local_serving_*`, `test_all_task_routes_and_trace_retrieval` |
| **Task 2 — Constrained JSON** | `backend/app/tasks.py` (`json_task`, `parse_object`, `SCHEMA`), `backend/app/grammar.py` (`build_task_output_gbnf`) | `POST /api/v1/tasks/json/run` / `python -m app.cli json` | `test_json_*`, `test_gbnf_*`, `test_json_task_degrades_*` |
| **Task 3 — Tool calling shim** | `backend/app/tasks.py` (`tools_task`, `TOOLS`) | `POST /api/v1/tasks/tools/run` | `test_tool_*` |
| **Task 4 — 20-prompt benchmark** | `backend/app/tasks.py` (`benchmark`, `PROMPTS`, `_estimate_cost`) | `POST /api/v1/benchmarks/run` | `test_benchmark_*` |
| **Task 5 — Fallback router** | `backend/app/tasks.py` (`router_task`) | `POST /api/v1/tasks/router/run` | `test_router_*` |
| **Guardrails (all tasks)** | `backend/app/providers.py`, `backend/app/tasks.py`, `backend/app/db.py`, `backend/app/main.py` | Enforced server-side on every route | `test_providers.py`, `test_input_budget_rejected`, `test_empty_input_rejected_with_trace`, `test_trace_redacts_secrets_*`, `test_no_hardcoded_secret_patterns_in_source`, `test_oversized_goal_is_traced_as_budget_rejected` |
| **Dashboard UI** | `frontend/src/main.tsx`, `frontend/src/style.css` | Served via Vite (`:5173`) or FastAPI SPA (`:8000`) | `tsc --noEmit`, `vite build`, Docker smoke test |
| **Container & CI/CD** | `Dockerfile`, `.dockerignore`, `.github/workflows/ci-cd.yml` | Single-container `:8000` | Docker build + live smoke test; YAML DAG validation |

## Current Verification Status

- **Automated tests**: `61 passed, 0 failed` (`pytest -v` in 8.93s across 5 modules; mock providers for test isolation).
- **Frontend build**: `tsc --noEmit` (`0` errors) and `vite build` (`dist/` built in 2.83s).
- **Secret scan**: `0` hardcoded credential matches in `backend/app` and `frontend/src`.
- **Docker image**: Built (`open-source-models-assessment:local`, ~239 MiB, non-root `appuser`).
- **Live Ollama executions (`qwen2.5:3b`)**: All 5 tasks + live budget guardrail executed against running Ollama via Docker (`http://localhost:8016` → `host.docker.internal:11434/v1`) and saved under `traces/live-*.json` (20-prompt benchmark: `20/20` OK, `2,167.89 ms` mean latency, `44.08 tok/s`, `920/1,916` tokens).
- **Remaining external/manual items**: Optional `HOSTED_API_KEY` is unset (hosted comparison marked `comparison_complete: false`, cost `unavailable`); GitHub repository publication and the Loom/YouTube demo video are manual external steps.
