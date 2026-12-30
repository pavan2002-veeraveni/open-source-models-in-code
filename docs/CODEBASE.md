# Codebase Reference

## Directory Structure

```text
open-source-models-assessment-app/
├── .dockerignore                  # Excludes secrets, venv, node_modules, tests, docs, local data
├── .gitignore                     # Excludes .env, data/, .venv/, node_modules/, dist/, caches
├── Dockerfile                     # 3-stage production build (Node 22 → Python 3.12 venv → non-root runtime)
├── README.md                      # Quickstart, verified outputs, reflection, and demo checklist
├── .github/
│   └── workflows/
│       └── ci-cd.yml              # Single CI/CD pipeline (backend CI, frontend CI, Docker smoke test, GHCR publish)
├── backend/
│   ├── .env.example               # Safe placeholder environment variables
│   ├── .gitignore                 # Backend-specific ignores (.env, data/, caches)
│   ├── requirements.txt           # Exact pinned Python dependencies
│   ├── app/
│   │   ├── __init__.py
│   │   ├── cli.py                 # Single-command CLI runner for all 5 tasks + Markdown benchmark table
│   │   ├── config.py              # Dataclass Settings loaded from environment via python-dotenv
│   │   ├── db.py                  # SQLite context manager, schema init, run/trace/benchmark persistence, redaction
│   │   ├── grammar.py             # Strict GBNF grammar builder for llama.cpp / non-native structured output
│   │   ├── main.py                # FastAPI app, CORS, /api/v1 routes, optional single-container SPA serving
│   │   ├── providers.py           # OpenAI SDK adapter, timeout, capped exponential backoff retry, readiness helper
│   │   └── tasks.py               # All 5 assessment tasks, strict JSON schema parser, tool registry, benchmark metrics
│   ├── migrations/
│   │   └── 001_init.sql           # Relational DDL for runs, traces, and benchmark_cases tables
│   └── tests/
│       ├── test_api.py            # 8 FastAPI HTTP integration tests (TestClient)
│       ├── test_edge_cases.py     # 13 SPA/traversal, CORS, typed SDK error, latency, edge-case, Vercel loopback & CLI tests
│       ├── test_grammar_and_cli.py # 7 unit tests for GBNF grammar, degradation, router policy, CLI, table formatting
│       ├── test_providers.py      # 5 unit tests for retries, caps, timeouts, usage handling, config
│       └── test_tasks.py          # 28 unit & guardrail tests for Tasks 1–5, redaction, and secret scan
├── frontend/
│   ├── index.html                 # HTML entry point ("Open Models Assessment")
│   ├── package.json               # Pinned npm dependencies and build scripts
│   ├── package-lock.json          # Reproducible npm lockfile (used by npm ci in Docker & CI)
│   ├── tsconfig.json              # Strict TS config (typeRoots scoped to ./node_modules/@types)
│   └── src/
│       ├── main.tsx               # React 19 dashboard (task runner, status cards, benchmark table, trace stream)
│       ├── style.css              # Dashboard styling
│       └── vite-env.d.ts          # Vite client type declarations (import.meta.env)
├── docs/                          # Technical documentation suite
├── outputs/
│   └── context_master_prompt.md   # Build specification / master prompt
└── traces/
    ├── README.md                  # Guidance for saving sanitized real execution traces
    └── fixtures/
        ├── fallback-failure.json  # Illustrative fixture (not live execution)
        ├── json-success.json      # Illustrative fixture (not live execution)
        └── tool-call.json         # Illustrative fixture (not live execution)
```

## Module Responsibilities

### Backend (`backend/app/`)

| File | Key Symbols | Responsibility |
| --- | --- | --- |
| `config.py` | `Settings`, `settings` | Calls `load_dotenv()` and reads provider URLs, models, keys, DB path, timeout, input cap, step cap, and retry cap from env vars. |
| `db.py` | `connect`, `init_db`, `create_run`, `finish_run`, `trace`, `get_traces`, `get_run`, `save_benchmark_case` | Context-managed SQLite access (`commit`/`rollback`/`close`), table/index initialization, structured event persistence, and secret-key redaction (`key`, `secret`, `password`, `authorization`, `credential`). |
| `providers.py` | `ModelProvider`, `ProviderError`, `local`, `hosted`, `ready`, `_is_timeout_error`, `_is_transient_error` | Wraps `openai.OpenAI` with `max_retries=0` so retries, backoff, timeouts, and per-attempt latency are controlled and traced inside the application. |
| `tasks.py` | `SCHEMA`, `SYSTEM`, `TOOLS`, `PROMPTS`, `BENCHMARK_VERSION`, `validate_input`, `parse_object`, `local_serving`, `json_task`, `tools_task`, `router_task`, `benchmark` | Core business logic for all 5 Topic 16 tasks, strict output validation/quarantine, tool allowlist dispatch, benchmark aggregation, and optional cost calculation. |
| `main.py` | `app`, `Goal`, `lifespan`, `_cors_origins`, `serve_spa` | FastAPI HTTP boundary with startup DB init, configurable CORS, typed routes, `Goal` max_length DoS guard (`100000`), and optional static SPA serving when `STATIC_DIR/index.html` exists. |

### Frontend (`frontend/src/`)

| File | Responsibility |
| --- | --- |
| `main.tsx` | Single-page React 19 UI with sidebar navigation for all 5 tasks, local/hosted readiness cards, prompt input with 12,000-char counter, HTTP error handling, execution result panel, benchmark table, and copyable JSON trace stream. Resolves API base URL via `import.meta.env.VITE_API_BASE_URL \|\| (import.meta.env.DEV ? 'http://localhost:8000/api/v1' : '/api/v1')`. |
| `style.css` | Layout, dark/light visual styling, responsive cards, status indicators, JSON output box, benchmark table, and trace timeline styles. |
| `vite-env.d.ts` | Exposes Vite `import.meta.env` types to TypeScript. |

## Pinned Dependencies

### Python (`backend/requirements.txt`)

| Package | Version | Role |
| --- | --- | --- |
| `fastapi` | `0.115.12` | HTTP API framework & OpenAPI docs |
| `uvicorn[standard]` | `0.34.0` | ASGI server (with `uvloop` on Linux, `httptools`, `websockets`, `watchfiles`) |
| `openai` | `1.68.2` | OpenAI-compatible SDK client for Ollama/vLLM and hosted endpoints |
| `pydantic` | `2.10.6` | Request validation & schemas |
| `python-dotenv` | `1.0.1` | `.env` loading for local development |
| `pytest` | `8.3.5` | Automated test runner |
| `httpx` | `0.28.1` | HTTP client used by FastAPI `TestClient` |

### Node.js (`frontend/package.json` + `frontend/package-lock.json`)

| Package | Version | Role |
| --- | --- | --- |
| `react` | `19.0.0` | UI library |
| `react-dom` | `19.0.0` | DOM renderer |
| `vite` | `6.4.6` | Dev server & production bundler (`npm audit`: 0 vulnerabilities) |
| `@vitejs/plugin-react` | `4.3.4` | React Fast Refresh & JSX transform |
| `typescript` | `5.7.3` | Strict static type checker |
| `@types/react` | `19.0.8` | React TypeScript definitions |
| `@types/react-dom` | `19.0.3` | React DOM TypeScript definitions |
| `lucide-react` | `0.468.0` | Icon library |

## Environment Variables

| Variable | Default (`config.py` / `Dockerfile`) | Purpose |
| --- | --- | --- |
| `LOCAL_BASE_URL` | `http://localhost:11434/v1` (Docker: `http://host.docker.internal:11434/v1`) | OpenAI-compatible local inference endpoint |
| `LOCAL_API_KEY` | `ollama` | Local server API key placeholder |
| `LOCAL_MODEL` | `qwen2.5:7b-instruct` | Local model identifier |
| `HOSTED_API_KEY` | `""` (empty) | Optional hosted provider key (server-side only, never returned by API) |
| `HOSTED_BASE_URL` | `https://api.openai.com/v1` | Optional hosted OpenAI-compatible endpoint |
| `HOSTED_MODEL` | `gpt-4o-mini` | Hosted model for fallback and benchmark comparison |
| `DATABASE_PATH` | `./data/assessment.db` (Docker: `/app/data/assessment.db`) | SQLite database file path |
| `REQUEST_TIMEOUT_SECONDS` | `30` | Per-call SDK timeout |
| `MAX_INPUT_CHARS` | `12000` | Server-side input budget cap (traced as `budget_rejected` when exceeded) |
| `MAX_STEPS` | `4` | Hard cap on tool-shim loop iterations |
| `MAX_RETRIES` | `2` | Hard cap on transient error retries (max `MAX_RETRIES + 1` attempts) |
| `JSON_CONSTRAINT_MODE` | `json_schema` | JSON constraint mode: `json_schema` (auto-degrades to `json_object`), `gbnf` (extra_body grammar), or `json_object` |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Comma-separated allowed CORS origins |
| `STATIC_DIR` | `backend/static` (Docker: `/app/static`) | Optional built SPA directory served by FastAPI |
| `HOSTED_INPUT_COST_PER_1M` | unset | Optional USD per 1M input tokens for hosted benchmark cost estimation |
| `HOSTED_OUTPUT_COST_PER_1M` | unset | Optional USD per 1M output tokens for hosted benchmark cost estimation |
| `HOST` / `PORT` | `0.0.0.0` / `8000` (Docker runtime) | Uvicorn bind address and port |
| `VITE_API_BASE_URL` | Dev: `http://localhost:8000/api/v1`, Build: `/api/v1` | Frontend API base URL (build-time) |
