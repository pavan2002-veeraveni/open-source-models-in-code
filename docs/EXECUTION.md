# Execution Guide

## Prerequisites

- **Local development**: Python 3.10+ (verified with 3.13.15), Node.js 18+ (verified with 24.13.0), npm (verified with 11.21.3).
- **Container mode**: Docker Engine (verified with 29.10.2).
- **Live local inference**: Ollama (or vLLM) serving an OpenAI-compatible endpoint.
- **Optional hosted fallback/comparison**: `HOSTED_API_KEY` environment variable (never commit keys).

## Option A — Local Development (Backend + Frontend)

### 1. Start Ollama & pull model (required for live local inference)

```powershell
ollama pull qwen2.5:7b-instruct
ollama serve
```

### 2. Configure & start backend (`:8000`)

```powershell
cd backend
Copy-Item .env.example .env
# Dependencies (already installed in backend\.venv if set up in this workspace)
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt

# Optional: enable hosted fallback/comparison & cost calculation
# $env:HOSTED_API_KEY = "your-key-here"
# $env:HOSTED_INPUT_COST_PER_1M = "0.15"
# $env:HOSTED_OUTPUT_COST_PER_1M = "0.60"

.\.venv\Scripts\uvicorn.exe app.main:app --reload
```

### 3. Start frontend (`:5173`)

```powershell
cd frontend
npm ci
npm run dev
```

Open `http://localhost:5173`. API docs are at `http://localhost:8000/docs`.

## Option B — Single-Container Production Docker (`:8000`)

Build and run both FastAPI and the compiled React SPA from one container:

```powershell
docker build -t open-source-models-assessment:local .
docker run --rm -p 8000:8000 -v assessment_data:/app/data `
  -e LOCAL_BASE_URL=http://host.docker.internal:11434/v1 `
  open-source-models-assessment:local
```

With optional hosted fallback and pricing:

```powershell
docker run --rm -p 8000:8000 -v assessment_data:/app/data `
  -e LOCAL_BASE_URL=http://host.docker.internal:11434/v1 `
  -e HOSTED_API_KEY=$env:HOSTED_API_KEY `
  -e HOSTED_INPUT_COST_PER_1M=0.15 `
  -e HOSTED_OUTPUT_COST_PER_1M=0.60 `
  open-source-models-assessment:local
```

Open `http://localhost:8000` (API docs at `http://localhost:8000/docs`).

## Running Each Assessment Task (Single Command per Task)

With the server running on `http://localhost:8000`:

```powershell
# Health & provider readiness (secrets redacted)
Invoke-RestMethod http://localhost:8000/api/v1/health | ConvertTo-Json -Depth 5

# Task 1: Local serving
Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/v1/tasks/local-serving/run `
  -ContentType "application/json" -Body '{"goal":"Explain local inference in one sentence."}'

# Task 2: Constrained JSON
Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/v1/tasks/json/run `
  -ContentType "application/json" -Body '{"goal":"Summarize quantization in JSON."}'

# Task 3: Tool calling shim
Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/v1/tasks/tools/run `
  -ContentType "application/json" -Body '{"goal":"Look up qwen2.5 quantization details and answer."}'

# Task 4: 20-prompt benchmark
Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/v1/benchmarks/run

# Task 5: Fallback router
Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/v1/tasks/router/run `
  -ContentType "application/json" -Body '{"goal":"Return a concise JSON answer about vLLM."}'

# Inspect run & structured traces (replace <RUN_ID>)
Invoke-RestMethod http://localhost:8000/api/v1/runs/<RUN_ID> | ConvertTo-Json -Depth 6
Invoke-RestMethod http://localhost:8000/api/v1/runs/<RUN_ID>/traces | ConvertTo-Json -Depth 6
```

## Running Automated Verification Checks

```powershell
# Backend compile, tests, and migration validation
cd backend
.\.venv\Scripts\python.exe -m compileall -q app tests
$env:PYTHONPATH = "."
.\.venv\Scripts\pytest.exe -v

# Frontend typecheck and production build
cd ..\frontend
.\node_modules\.bin\tsc.cmd --noEmit
npm run build

# Secret hygiene scan
cd ..
Get-ChildItem -Path backend\app,frontend\src -Recurse -File |
  Select-String -Pattern 'sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|xoxb-[A-Za-z0-9-]{20,}' |
  Measure-Object | Select-Object -ExpandProperty Count
```

## Capturing Live Sanitized Trace Evidence

Once Ollama is running (and optional `HOSTED_API_KEY` is set), save sanitized trace JSON responses under `traces/` (do not include personal or secret data):

```powershell
Invoke-RestMethod http://localhost:8000/api/v1/runs/<RUN_ID>/traces |
  ConvertTo-Json -Depth 6 | Set-Content -Encoding utf8 traces\live-task-run.json
```

## CI/CD Activation

Initialize a standalone Git repository at this project root (`git init`), commit the files (`.gitignore` excludes `.env`, `data/`, `.venv/`, `node_modules/`, `dist/`), and push to GitHub. `.github/workflows/ci-cd.yml` runs automatically on pushes/PRs to `main` and version tags (`v*.*.*`), publishing container images to GHCR (`ghcr.io/<owner>/<repo>`) on `main` and version tags.

## Troubleshooting

| Symptom | Cause | Resolution |
| --- | --- | --- |
| `local call failed: APIConnectionError` | Ollama is not running or wrong `LOCAL_BASE_URL` | Run `ollama serve`; inside Docker on Windows/macOS use `http://host.docker.internal:11434/v1` |
| `hosted fallback is not configured` | `HOSTED_API_KEY` is unset or whitespace | Set `HOSTED_API_KEY` in `backend/.env` or Docker `-e HOSTED_API_KEY=...` |
| `TS6053: .../aria-query/index.d.ts` | Stray `@types` in a parent directory | Already fixed in `frontend/tsconfig.json` via `"typeRoots": ["./node_modules/@types"]` |
| Cost shown as `unavailable` | No pricing env vars set | Intentional; set `HOSTED_INPUT_COST_PER_1M` and `HOSTED_OUTPUT_COST_PER_1M` if desired |
| Container volume permission error on Linux | Mounted host dir not writable by `uid=10001` | Run `chown 10001:10001 <host-dir>` or use a named Docker volume (`-v assessment_data:/app/data`) |
