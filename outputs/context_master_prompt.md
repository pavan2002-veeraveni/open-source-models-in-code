# Topic 16 Open Source Models — Full Stack Build Context and Master Prompt

## Project context

Build a runnable full stack application that demonstrates the Topic 16 hands-on assessment: local inference, constrained JSON, prompt-based tool calling, a 20-prompt benchmark against a hosted model, and local-to-hosted fallback. The application must make the mechanisms executable and observable. A dashboard alone, mocked results, or a simulated model response does not satisfy the assessment.

The supplied assessment is the source of truth. Its required evidence includes source code, a one-command run path for each task, passing automated success and failure tests, structured traces, terminal output, setup documentation, exact dependency pins, and a written reflection. Keep secrets in environment variables and out of the repository. Treat hosted model access as optional at runtime when credentials are absent; report that state clearly and keep local-only tasks usable.

No application source files were present in the inspected workspace when this context was prepared. The build agent should inspect the actual repository and its instructions before choosing or changing a stack. If it is empty, a practical starting point is React + TypeScript + Vite for the frontend, FastAPI + Python for the backend, Ollama as the default local OpenAI-compatible server, and SQLite for local development with a PostgreSQL-compatible persistence layer/configuration for deployment. Keep the model/provider layer isolated so vLLM or another OpenAI-compatible endpoint can be configured without rewriting task logic.

## Proposed system design

### Frontend

Create a responsive assessment dashboard with:

- Overview of the five tasks and live readiness indicators for the local endpoint and hosted provider.
- A task page for each: local serving, constrained JSON, tool shim, benchmark, and fallback router.
- Forms with input limits and explicit run controls. Display run state, elapsed time, and clear errors.
- Results panels that distinguish validated output from quarantined failures.
- Benchmark table for 20 prompts showing provider, success/quality result, latency, tokens/sec, and estimated cost where available.
- Trace viewer for structured model/tool calls and retry, timeout, validation, budget, and step-limit events.
- Evidence area with links or downloads for run artifacts, test output, and README instructions.
- Configuration/status panel that shows provider readiness without revealing secret values.

### Backend

Expose a versioned HTTP API (for example, /api/v1) with typed request and response schemas. Keep routes thin and put business logic in services:

- Task services implement each assessment mechanism.
- Provider adapters wrap the OpenAI SDK for Ollama/vLLM-compatible local endpoints and the hosted provider.
- A strict JSON parser/validator validates schema and allowed actions before returning anything to the UI.
- The tool shim uses an allowlisted registry, strict argument schemas, bounded execution, explicit step caps, and retry only for recoverable failures.
- The router evaluates local output validation/confidence policy and calls hosted fallback only when configured and needed.
- A benchmark runner executes a fixed, versioned set of 20 prompts, records per-case metrics, and computes aggregate metrics. Do not claim quality is measured unless a documented rubric or evaluator is actually applied. Keep hosted costs marked unavailable when pricing/token data is unavailable.
- All external requests have a timeout, capped exponential backoff for transient errors, token/input limits, and structured trace events.
- Never log API keys or raw sensitive user data. Persist trace IDs and safe metadata.

### Persistence

Use migrations and a repository/data-access layer. Persist:

- Task run metadata and status.
- Validated outputs and quarantined error summaries.
- Benchmark runs and per-prompt measurements.
- Structured traces/events with timestamps, trace ID, provider, model, operation, attempt, duration, token usage when supplied, and outcome.
- Application configuration metadata, excluding secret values.

Use SQLite for simple local startup if that best fits the repository; keep database URL configuration and migrations compatible with PostgreSQL for deployment. Do not persist secrets. Document retention and provide a way to clear generated runs/traces.

### Suggested API surface

- GET /api/v1/health — application and dependency readiness, with secrets redacted.
- GET /api/v1/tasks — task descriptions and readiness.
- POST /api/v1/tasks/local-serving/run
- POST /api/v1/tasks/json/run
- POST /api/v1/tasks/tools/run
- POST /api/v1/benchmarks/run — exactly 20 configured prompts per complete benchmark.
- GET /api/v1/benchmarks/{run_id}
- POST /api/v1/router/run
- GET /api/v1/runs/{run_id}/traces
- GET /api/v1/evidence and/or GET /api/v1/evidence/{artifact_id}

Use async/background execution only if the UI can reliably show progress and retrieve final results after refresh. Otherwise use a bounded synchronous request and explain its timeout behavior.

## Workflow pipeline

1. **Inspect** — Read repository files, existing tests, README, dependency manifests, and applicable AGENTS.md instructions. Identify existing architecture and preserve it.
2. **Plan** — Map each assessment requirement to code modules, API routes, UI screens, tests, traces, and evidence artifacts. Note gaps and assumptions in the README.
3. **Configure** — Load environment configuration, verify local endpoint/model readiness, detect optional hosted credentials, and report readiness without exposing values.
4. **Accept request** — Validate payload shape, length, token budget, permitted task/action, and per-run limits before calling any model.
5. **Execute** — Call the configured provider with per-call timeout. Apply bounded retry with exponential backoff only to transient errors. Enforce hop/loop/step caps.
6. **Validate** — Parse and validate model output against strict schemas and tool allowlists. Never return unvalidated content as a successful result. Preserve invalid output only in a sanitized quarantine record.
7. **Fallback** — If local validation or configured confidence policy fails, call the hosted provider when enabled. Record why it happened. If unavailable, return a clear safe failure.
8. **Persist and trace** — Write run status, measurements, and structured trace events. Record provider/model, timing, attempts, token usage if returned, and validation outcome.
9. **Present evidence** — Update the UI with status, validated result, metrics, traces, and artifact links.
10. **Verify and package** — Run automated tests; execute the documented commands where environment permits; save reproducible evidence; pin dependencies; update README, reflection, and demo checklist.

## Workflow architecture

```mermaid
flowchart LR
  U[User] --> FE[React assessment dashboard]
  FE --> API[FastAPI versioned API]
  API --> G[Request validation and budget limits]
  G --> S[Task services]
  S --> P[Provider adapter]
  P --> L[Local Ollama or vLLM]
  P --> H[Hosted provider]
  S --> V[Strict output validation]
  V -->|valid| D[Persistence layer]
  V -->|invalid or policy failure| R[Fallback router]
  R --> H
  R -->|unavailable or failed| Q[Quarantine safe failure]
  H --> V
  D --> DB[(SQLite / PostgreSQL)]
  S --> T[Structured trace service]
  R --> T
  T --> DB
  D --> FE
  T --> FE
```

## Master prompt for the coding agent

Copy the prompt below into the agent that will work in the repository.

---

You are the implementation agent for **Topic 16 — Implement Open Source Models in Code**, building a complete, runnable full stack application from the requirements and the repository that is actually present.

### 1. Start with repository discovery

Before editing, inspect the full repository tree, README, dependency files, tests, environment examples, git status, and all applicable AGENTS.md or project instructions. Summarize the current stack and existing conventions. Do not overwrite or replace working code just to match a preferred stack. If the repo is empty, use Python 3.10+ with FastAPI for the backend, React + TypeScript + Vite for the frontend, Ollama as the default local OpenAI-compatible server, and SQLite locally with PostgreSQL-ready configuration. State any assumptions in README.

Map each required assessment deliverable to its implementation file, UI/API entry point, automated test, and evidence artifact before coding. Then implement the work incrementally, keeping the complete project in one folder and making a git commit after each task when git is initialized and commits are available. Never commit secrets or personal data.

### 2. Implement the five real assessment tasks

1. **Local serving:** call a configured local Ollama or vLLM OpenAI-compatible endpoint with the OpenAI SDK. Provide a documented single command and success/failure automated tests.
2. **Grammar-constrained JSON:** implement constrained JSON using an actual supported mechanism for the chosen local model/server. If the backend lacks native structured output, use a real grammar/JSON-schema constraint mechanism. Do not label prompt-only JSON instructions as grammar-constrained. Parse and validate the result before returning it. Document the actual mechanism and its limitations.
3. **Tool calling shim:** implement a prompt-based tool protocol with a strict parser, allowlisted tools, typed argument validation, bounded tool execution, and capped retry. Never execute arbitrary model-provided code or call an unregistered tool.
4. **Benchmark:** run exactly 20 fixed, versioned prompts against the local model and hosted model when available. Capture latency, token counts and tokens/sec when available, success/quality under a documented rubric, and cost only when it can be calculated from declared pricing and token usage. Report missing data as unavailable, not as zero. Include per-prompt results and aggregate summaries. Support a local-only run if hosted credentials are absent, clearly labeling the comparison incomplete.
5. **Fallback router:** validate local response and apply a documented confidence/validation policy. When it fails and hosted provider configuration is available, perform hosted fallback. Trace the reason and outcome. If fallback is unavailable or invalid, return a safe failure and quarantine the invalid result.

All model-generated content must be validated before being returned as successful output.

### 3. Enforce guardrails in every task

- Hard cap on loop iterations, tool steps, and provider hops; log the cap event.
- Per-call timeout; test and trace timeout handling.
- Exponential backoff for transient errors only, with capped attempts; trace each retry.
- Input/token budget enforcement before provider calls; test and trace rejection.
- Strict validation and safe quarantine of invalid model output.
- API keys only from environment variables. Include a safe .env.example with placeholders, add real secret files to .gitignore, and ensure logs/traces do not contain keys.
- Keep logs structured and include trace/run IDs. Redact or omit sensitive request content.
- Avoid unbounded concurrency and uncontrolled benchmark fan-out.

### 4. Build a usable frontend and backend

Implement frontend and backend separately with clear boundaries. The frontend must include overview/readiness, task run screens, benchmark results, traces, error states, and evidence access. The backend must expose typed versioned APIs, isolate provider adapters from task logic, persist runs/metrics/traces through a repository layer, and apply validation and limits server-side. The UI must not be trusted for security or schema enforcement.

Add database models and migrations. Support local development with clear setup commands. Include health checks and a readiness state that distinguishes application, local model, and optional hosted provider. Never show secret values.

### 5. Evidence and repository deliverables

Produce:

- Source for all five tasks and both frontend/backend.
- Exact pinned dependency versions (requirements lock/pins or equivalent package lock).
- Automated success and failure tests for every task, including guardrail cases.
- At least three structured JSON traces, generated from real executions or clearly labeled test fixtures.
- Reproducible terminal output/test results saved under an evidence or traces folder.
- README with environment setup, model download/start steps, one documented run command per task, frontend/backend commands, API notes, architecture/workflow diagram, limitations, and an approximately 300-word reflection.
- A concise demo script/checklist covering the required Loom/YouTube demonstration.
- Public GitHub publication instructions or repository URL only if the environment actually supports authorized publication. Never claim a public repository or video exists when it has not been published.

Do not fabricate successful model calls, benchmark measurements, traces, tests, or demo links. Clearly distinguish actual execution output from fixture-based tests. Do not add fake provider responses as implementation; mocks are allowed only in automated tests.

### 6. Execution order

Work in small vertical slices: repository discovery and plan; backend configuration/providers; local serving; constrained JSON; tool shim; router; benchmark; persistence/tracing; frontend; tests/evidence/docs. Keep the app runnable after each slice. After each task, run its automated tests and the documented command where services and credentials allow. If an external dependency (Ollama, model download, hosted API key, Docker, browser) is unavailable, complete all independent work and document the exact blocked verification without fabricating output.

Before finishing, inspect the diff and run the full test suite plus available static checks. Report changed files, commands run and their actual results, known limitations, and any blocked evidence clearly. Do not stop after presenting an architecture; implement the requested runnable application.

---

## Delivery checklist

- [ ] Repository discovery and requirement-to-file map completed.
- [ ] Frontend and backend run from documented commands.
- [ ] Local endpoint call succeeds when Ollama/vLLM and model are available.
- [ ] Five assessment tasks implemented and each has success/failure tests.
- [ ] Guardrails are enforced and traceable in each task.
- [ ] Benchmark dataset contains 20 prompts and reports honest metrics.
- [ ] Persistence and migrations work locally.
- [ ] Structured traces and execution evidence are present.
- [ ] Secrets and personal data are absent from tracked files and artifacts.
- [ ] README, reflection, architecture/workflow, and demo checklist are complete.

