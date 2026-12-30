import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import db
from .providers import hosted, local, ready
from .tasks import benchmark, json_task, local_serving, router_task, tools_task


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_db()
    yield


def _cors_origins() -> list[str]:
    raw = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


app = FastAPI(title="Open Source Models Assessment", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class Goal(BaseModel):
    # Allow payloads above settings.max_input_chars (default 12,000) to reach validate_input()
    # so budget rejections produce structured traces; still cap at 100,000 chars for DoS protection.
    goal: str = Field(min_length=1, max_length=100000)


@app.get("/api/v1/health")
def health():
    return {"status": "ok", "providers": {"local": ready(local), "hosted": ready(hosted)}}


@app.get("/api/v1/tasks")
def tasks():
    return [{"id": "local-serving", "name": "Local serving", "description": "OpenAI SDK call to local endpoint"},
            {"id": "json", "name": "Constrained JSON", "description": "JSON Schema constrained response and strict validation"},
            {"id": "tool-shim", "name": "Tool calling shim", "description": "Prompt protocol, strict parser, allowlisted tool"},
            {"id": "benchmark", "name": "Benchmark", "description": "20 prompts, latency, token throughput, quality indicator"},
            {"id": "fallback-router", "name": "Fallback router", "description": "Validated local output with hosted fallback"}]


@app.post("/api/v1/tasks/local-serving/run")
def run_local(body: Goal): return local_serving(body.goal)


@app.post("/api/v1/tasks/json/run")
def run_json(body: Goal): return json_task(body.goal)


@app.post("/api/v1/tasks/tools/run")
def run_tools(body: Goal): return tools_task(body.goal)


@app.post("/api/v1/tasks/router/run")
def run_router(body: Goal): return router_task(body.goal)


@app.post("/api/v1/benchmarks/run")
def run_benchmark(): return benchmark()


@app.get("/api/v1/runs/{run_id}")
def get_run(run_id: str):
    value = db.get_run(run_id)
    if not value: raise HTTPException(404, "Run not found")
    return value


@app.get("/api/v1/runs/{run_id}/traces")
def traces(run_id: str):
    if not db.get_run(run_id): raise HTTPException(404, "Run not found")
    return db.get_traces(run_id)


# Optional single-container SPA serving (used in Docker production image; inactive if STATIC_DIR is absent)
_static_root = Path(os.getenv("STATIC_DIR", str(Path(__file__).resolve().parent.parent / "static"))).resolve()
_index_file = _static_root / "index.html"

if _index_file.is_file():
    _assets_dir = _static_root / "assets"
    if _assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(_assets_dir)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str):
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(404, "Not found")
        if full_path:
            candidate = (_static_root / full_path).resolve()
            if candidate.is_relative_to(_static_root) and candidate.is_file():
                return FileResponse(candidate)
        return FileResponse(_index_file)
