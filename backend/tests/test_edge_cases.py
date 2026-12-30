import importlib
import json
import os
import time

import httpx
import pytest
from fastapi.testclient import TestClient
from openai import APIConnectionError, APITimeoutError, BadRequestError, RateLimitError

from app import cli, db, main, providers, tasks


@pytest.fixture(autouse=True)
def database(tmp_path, monkeypatch):
    monkeypatch.setattr(db.settings, "database_path", str(tmp_path / "edge.sqlite"))
    db.init_db()


class StubProvider:
    def __init__(self, outputs=None, name="local", configured=True, error=None):
        self.outputs = outputs or []
        self.name = name
        self.configured = configured
        self.error = error
        self.calls = []

    def complete(self, messages, run_id, response_format=None, max_tokens=400, extra_body=None):
        self.calls.append({"messages": messages, "response_format": response_format, "extra_body": extra_body})
        if self.error:
            raise self.error
        raw = self.outputs[min(len(self.calls) - 1, len(self.outputs) - 1)]
        return {
            "text": raw,
            "latency_ms": 18.5,
            "input_tokens": 11,
            "output_tokens": 7,
            "tokens_per_second": 378.38,
            "provider": self.name,
            "model": f"{self.name}-model",
        }


# --- FastAPI CORS & SPA static serving security ---

def test_cors_origins_env_parsing(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", " https://a.example , , https://b.example  ")
    assert main._cors_origins() == ["https://a.example", "https://b.example"]


def test_spa_static_serving_and_path_traversal_blocked(tmp_path, monkeypatch):
    static_dir = tmp_path / "static"
    assets_dir = static_dir / "assets"
    assets_dir.mkdir(parents=True)
    (static_dir / "index.html").write_text("<html><title>Open Models Assessment</title></html>", encoding="utf-8")
    (assets_dir / "bundle.js").write_text("console.log('ok');", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("TOP_SECRET", encoding="utf-8")

    monkeypatch.setenv("STATIC_DIR", str(static_dir))
    reloaded = importlib.reload(main)
    try:
        with TestClient(reloaded.app) as client:
            root = client.get("/")
            assert root.status_code == 200
            assert "Open Models Assessment" in root.text

            spa_route = client.get("/tasks/benchmark")
            assert spa_route.status_code == 200
            assert "Open Models Assessment" in spa_route.text

            asset = client.get("/assets/bundle.js")
            assert asset.status_code == 200
            assert "console.log" in asset.text

            api_404 = client.get("/api/v1/nonexistent")
            assert api_404.status_code == 404

            # Attempt traversal; must never leak sibling secret file
            traversal = client.get("/%2e%2e/secret.txt")
            assert "TOP_SECRET" not in traversal.text
    finally:
        monkeypatch.delenv("STATIC_DIR", raising=False)
        importlib.reload(main)


# --- Provider SDK exception classification, ready(), and per-attempt latency ---

def test_provider_ready_omits_api_key():
    p = providers.ModelProvider("hosted", "https://api.openai.com/v1", "super-secret-value", "gpt-4o-mini")
    info = providers.ready(p)
    assert info == {"configured": True, "model": "gpt-4o-mini", "endpoint": "https://api.openai.com/v1"}
    assert "super-secret-value" not in json.dumps(info)


def test_provider_typed_openai_errors_classified_correctly():
    req = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
    resp_429 = httpx.Response(429, request=req)
    resp_400 = httpx.Response(400, request=req)

    assert providers._is_timeout_error(APITimeoutError(req)) is True
    assert providers._is_transient_error(APITimeoutError(req)) is True
    assert providers._is_transient_error(APIConnectionError(request=req)) is True
    assert providers._is_transient_error(RateLimitError("rate limit", response=resp_429, body=None)) is True
    assert providers._is_transient_error(BadRequestError("invalid 500 in text", response=resp_400, body=None)) is False

    class StatusErr(Exception):
        status_code = 503

    class ClientErr(Exception):
        status_code = 400

    assert providers._is_transient_error(StatusErr("unavailable")) is True
    assert providers._is_transient_error(ClientErr("bad input")) is False


def test_provider_latency_excludes_retry_sleep(monkeypatch):
    real_sleep = time.sleep
    monkeypatch.setattr(providers.settings, "max_retries", 1)
    monkeypatch.setattr(providers.time, "sleep", lambda _: real_sleep(0.05))
    calls = {"n": 0}

    class FakeCompletions:
        def create(self, **kwargs):
            calls["n"] += 1
            if calls["n"] == 1:
                raise ConnectionError("reset")
            from types import SimpleNamespace
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="ok"))],
                usage=SimpleNamespace(prompt_tokens=4, completion_tokens=4),
            )

    class FakeClient:
        def __init__(self, **kwargs):
            from types import SimpleNamespace
            self.chat = SimpleNamespace(completions=FakeCompletions())

    monkeypatch.setattr(providers, "OpenAI", FakeClient)
    db.create_run("latency-sep", "test")
    p = providers.ModelProvider("local", "http://localhost:11434/v1", "ollama", "qwen2.5:3b")
    info = p.complete([{"role": "user", "content": "hi"}], "latency-sep")
    assert info["total_elapsed_ms"] >= 45.0
    assert info["latency_ms"] < info["total_elapsed_ms"]


# --- Task edge cases ---

def test_json_object_mode_sends_json_object_response_format():
    p = StubProvider([json.dumps({"action": "final", "args": {}, "answer": "ok"})])
    out = tasks.json_task("hi", provider=p, constraint_mode="json_object")
    assert out["status"] == "succeeded"
    assert out["result"]["constraint_mode"] == "json_object"
    assert p.calls[0]["response_format"] == {"type": "json_object"}
    assert p.calls[0]["extra_body"] is None


def test_json_schema_does_not_degrade_on_timeout():
    p = StubProvider(error=providers.ProviderError("local call failed: APITimeoutError"))
    out = tasks.json_task("hi", provider=p, constraint_mode="json_schema")
    assert out["status"] == "failed"
    assert len(p.calls) == 1
    assert not any(t["event"] == "constraint_fallback" for t in db.get_traces(out["run_id"]))


def test_tool_rejects_unallowlisted_tool_and_respects_max_steps_1(monkeypatch):
    monkeypatch.setattr(tasks, "TOOLS", {})
    p = StubProvider([json.dumps({"action": "lookup", "args": {"query": "hi"}, "answer": ""})])
    out = tasks.tools_task("find", provider=p)
    assert out["status"] == "failed"
    assert "not allowlisted" in out["error"].lower()

    monkeypatch.setattr(tasks.settings, "max_steps", 1)
    p2 = StubProvider(["bad json"])
    out2 = tasks.tools_task("find", provider=p2)
    assert out2["status"] == "failed"
    assert len(p2.calls) == 1


def test_benchmark_records_empty_responses_honestly(monkeypatch):
    monkeypatch.setattr(tasks, "local", StubProvider(["   "], name="local"))
    monkeypatch.setattr(tasks, "hosted", StubProvider(configured=False, name="hosted"))
    out = tasks.benchmark()
    summary = out["result"]["summary"]["local"]
    assert summary["attempted"] == 20
    assert summary["count"] == 0
    assert summary["empty_count"] == 20
    assert summary["failed_count"] == 0
    assert summary["quality_pass_rate"] == 0.0
    assert summary["mean_latency_ms"] == 18.5
    assert all(c["status"] == "empty" for c in out["result"]["cases"])


def test_router_low_confidence_too_short_and_invalid_hosted_quarantined(monkeypatch):
    short_local = json.dumps({"action": "final", "args": {}, "answer": "x"})
    good_hosted = json.dumps({"action": "final", "args": {}, "answer": "full hosted answer"})
    monkeypatch.setattr(tasks, "local", StubProvider([short_local], name="local"))
    monkeypatch.setattr(tasks, "hosted", StubProvider([good_hosted], name="hosted", configured=True))
    out = tasks.router_task("short check")
    assert out["status"] == "succeeded"
    assert out["result"]["fallback"] is True
    assert out["result"]["fallback_reason"] == "low_confidence_too_short"

    monkeypatch.setattr(tasks, "hosted", StubProvider(["not json"], name="hosted", configured=True))
    failed = tasks.router_task("bad hosted")
    assert failed["status"] == "failed"
    assert any(t["event"] == "output_quarantined" for t in db.get_traces(failed["run_id"]))


def test_cli_all_remaining_subcommands_and_failure_exit_code(monkeypatch, capsys):
    good_json = json.dumps({"action": "final", "args": {}, "answer": "cli ok"})
    monkeypatch.setattr(tasks, "local", StubProvider([good_json], name="local"))
    monkeypatch.setattr(tasks, "hosted", StubProvider(configured=False, name="hosted"))

    assert cli.main(["local-serving", "--goal", "hi"]) == 0
    capsys.readouterr()
    assert cli.main(["tool-shim", "--goal", "hi"]) == 0
    capsys.readouterr()
    assert cli.main(["router", "--goal", "hi"]) == 0
    capsys.readouterr()

    monkeypatch.setattr(tasks, "local", StubProvider(name="local", error=providers.ProviderError("down")))
    assert cli.main(["local-serving", "--goal", "hi"]) == 1
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "failed"


def test_estimate_cost_ignores_invalid_or_negative_env_rates(monkeypatch):
    monkeypatch.setenv("HOSTED_INPUT_COST_PER_1M", "not-a-number")
    monkeypatch.setenv("HOSTED_OUTPUT_COST_PER_1M", "0.60")
    assert tasks._estimate_cost("hosted", 1000, 1000) is None

    monkeypatch.setenv("HOSTED_INPUT_COST_PER_1M", "-1.0")
    assert tasks._estimate_cost("hosted", 1000, 1000) is None

    monkeypatch.setenv("HOSTED_INPUT_COST_PER_1M", "0.15")
    assert tasks._estimate_cost("hosted", 1_000_000, 1_000_000) == 0.75
    assert tasks._estimate_cost("local", 1_000_000, 1_000_000) is None


def test_local_loopback_on_vercel_fails_fast_with_clear_reason(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    local_p = providers.ModelProvider("local", "http://localhost:11434/v1", "ollama", "qwen2.5:7b-instruct")
    info = providers.ready(local_p)
    assert info["configured"] is False
    assert "Vercel" in info["reason"]

    db.create_run("vercel-loopback", "local-serving")
    with pytest.raises(providers.ProviderError, match="LOCAL_BASE_URL"):
        local_p.complete([{"role": "user", "content": "hi"}], "vercel-loopback")
    events = db.get_traces("vercel-loopback")
    assert events[-1]["event"] == "provider_call_failed"
    assert events[-1]["details"]["reason"] == "cloud_loopback_unreachable"

    public_p = providers.ModelProvider("local", "https://api.example-vllm.com/v1", "key", "qwen2.5:7b-instruct")
    public_info = providers.ready(public_p)
    assert public_info["configured"] is True
    assert "reason" not in public_info
