import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

from .config import settings

SENSITIVE_SUBSTRINGS = ("key", "secret", "password", "authorization", "credential")


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    if settings.database_path != ":memory:":
        os.makedirs(os.path.dirname(os.path.abspath(settings.database_path)), exist_ok=True)
    db = sqlite3.connect(settings.database_path, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def init_db() -> None:
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS runs (
          id TEXT PRIMARY KEY, task TEXT NOT NULL, status TEXT NOT NULL,
          created_at TEXT NOT NULL, duration_ms REAL, result_json TEXT, error TEXT
        );
        CREATE TABLE IF NOT EXISTS traces (
          id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL,
          timestamp TEXT NOT NULL, event TEXT NOT NULL, details_json TEXT NOT NULL,
          FOREIGN KEY(run_id) REFERENCES runs(id)
        );
        CREATE TABLE IF NOT EXISTS benchmark_cases (
          id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL,
          prompt_index INTEGER NOT NULL, provider TEXT NOT NULL, latency_ms REAL,
          input_tokens INTEGER, output_tokens INTEGER, tokens_per_second REAL,
          quality_pass INTEGER, cost_usd REAL, status TEXT NOT NULL,
          FOREIGN KEY(run_id) REFERENCES runs(id)
        );
        CREATE INDEX IF NOT EXISTS traces_run_id_idx ON traces(run_id);
        CREATE INDEX IF NOT EXISTS benchmark_run_id_idx ON benchmark_cases(run_id);
        """)


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def create_run(run_id: str, task: str) -> None:
    with connect() as db:
        db.execute("INSERT INTO runs(id,task,status,created_at) VALUES(?,?,?,?)", (run_id, task, "running", now()))


def finish_run(run_id: str, status: str, result: Any = None, error: str | None = None, duration_ms: float | None = None) -> None:
    with connect() as db:
        db.execute("UPDATE runs SET status=?,result_json=?,error=?,duration_ms=? WHERE id=?",
                   (status, json.dumps(result, ensure_ascii=False) if result is not None else None, error, duration_ms, run_id))


def trace(run_id: str, event: str, details: dict[str, Any]) -> None:
    safe = {
        k: v
        for k, v in details.items()
        if not any(marker in k.lower() for marker in SENSITIVE_SUBSTRINGS)
    }
    with connect() as db:
        db.execute("INSERT INTO traces(run_id,timestamp,event,details_json) VALUES(?,?,?,?)",
                   (run_id, now(), event, json.dumps(safe, ensure_ascii=False, default=str)))


def get_traces(run_id: str) -> list[dict[str, Any]]:
    with connect() as db:
        rows = db.execute("SELECT timestamp,event,details_json FROM traces WHERE run_id=? ORDER BY id", (run_id,)).fetchall()
    return [{"timestamp": r[0], "event": r[1], "details": json.loads(r[2])} for r in rows]


def get_run(run_id: str) -> dict[str, Any] | None:
    with connect() as db:
        r = db.execute("SELECT id,task,status,created_at,duration_ms,result_json,error FROM runs WHERE id=?", (run_id,)).fetchone()
    if not r:
        return None
    return {"id": r[0], "task": r[1], "status": r[2], "created_at": r[3], "duration_ms": r[4],
            "result": json.loads(r[5]) if r[5] else None, "error": r[6]}


def save_benchmark_case(run_id: str, index: int, provider: str, data: dict[str, Any]) -> None:
    with connect() as db:
        db.execute("""INSERT INTO benchmark_cases(run_id,prompt_index,provider,latency_ms,input_tokens,
        output_tokens,tokens_per_second,quality_pass,cost_usd,status) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                   (run_id, index, provider, data.get("latency_ms"), data.get("input_tokens"), data.get("output_tokens"),
                    data.get("tokens_per_second"), data.get("quality_pass"), data.get("cost_usd"), data["status"]))
