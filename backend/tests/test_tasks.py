import json
import pathlib
import re

import pytest

from app import db, tasks


class FakeProvider:
    def __init__(self, outputs=None, fail=False, name="fake", configured=True, tps=400):
        self.outputs = outputs or []
        self.fail = fail
        self.name = name
        self.configured = configured
        self.tps = tps
        self.calls = 0
        self.seen_messages = []

    def complete(self, messages, run_id, response_format=None, max_tokens=400):
        self.calls += 1
        self.seen_messages.append(list(messages))
        if self.fail:
            raise RuntimeError("connection timeout")
        raw = self.outputs[min(self.calls - 1, len(self.outputs) - 1)]
        return {
            "text": raw,
            "latency_ms": 20.0,
            "input_tokens": 12,
            "output_tokens": 8,
            "tokens_per_second": self.tps,
            "provider": self.name,
            "model": f"{self.name}-model",
        }


@pytest.fixture(autouse=True)
def database(tmp_path, monkeypatch):
    monkeypatch.setattr(db.settings, "database_path", str(tmp_path / "test.sqlite"))
    db.init_db()


def good(action="final", answer="hello", args=None):
    if args is None:
        args = {"query": "weather"} if action == "lookup" else {}
    return json.dumps({"action": action, "args": args, "answer": answer})


# --- Task 1: Local serving ---

def test_local_serving_success_and_failure(monkeypatch):
    monkeypatch.setattr(tasks, "local", FakeProvider(["hello"], name="local"))
    ok = tasks.local_serving("say hello")
    assert ok["status"] == "succeeded"
    assert ok["result"]["answer"] == "hello"
    assert any(t["event"] == "output_validated" for t in db.get_traces(ok["run_id"]))

    monkeypatch.setattr(tasks, "local", FakeProvider(fail=True, name="local"))
    bad = tasks.local_serving("say hello")
    assert bad["status"] == "failed"
    assert any(t["event"] == "output_quarantined" for t in db.get_traces(bad["run_id"]))


def test_local_serving_rejects_empty_output(monkeypatch):
    monkeypatch.setattr(tasks, "local", FakeProvider(["   "], name="local"))
    out = tasks.local_serving("say hello")
    assert out["status"] == "failed"
    assert "empty" in out["error"].lower()
    assert any(t["event"] == "output_quarantined" for t in db.get_traces(out["run_id"]))


# --- Task 2: Constrained JSON ---

def test_json_success_and_invalid_quarantined():
    ok = tasks.json_task("hi", FakeProvider([good()]))
    assert ok["status"] == "succeeded"
    assert ok["result"]["action"] == "final"
    assert any(t["event"] == "output_validated" for t in db.get_traces(ok["run_id"]))

    out = tasks.json_task("hi", FakeProvider(["not json"]))
    assert out["status"] == "failed"
    assert any(t["event"] == "output_quarantined" for t in db.get_traces(out["run_id"]))


@pytest.mark.parametrize("bad_raw", [
    '```json\n{"action":"final","args":{},"answer":"hi"}\n```',
    json.dumps({"action": "final", "args": {}}),
    json.dumps({"action": "final", "args": {}, "answer": "hi", "extra": 1}),
    json.dumps({"action": "shell", "args": {}, "answer": "hi"}),
    json.dumps({"action": "final", "args": "not-a-dict", "answer": "hi"}),
    json.dumps({"action": "final", "args": {}, "answer": "   "}),
])
def test_json_strict_schema_rejects_invalid_shapes(bad_raw):
    out = tasks.json_task("hi", FakeProvider([bad_raw]))
    assert out["status"] == "failed"
    assert any(t["event"] == "output_quarantined" for t in db.get_traces(out["run_id"]))


# --- Task 3: Tool calling shim ---

def test_tool_success_and_parser_failure():
    out = tasks.tools_task("find", FakeProvider([good("lookup"), good()]))
    assert out["status"] == "succeeded"
    assert out["result"]["steps"] == 2
    events = [t["event"] for t in db.get_traces(out["run_id"])]
    assert "tool_executed" in events
    assert "output_validated" in events

    failed = tasks.tools_task("find", FakeProvider(["bad", "bad"]))
    assert failed["status"] == "failed"
    assert any(t["event"] == "output_quarantined" for t in db.get_traces(failed["run_id"]))


def test_tool_parser_retry_sends_corrective_feedback():
    provider = FakeProvider(["not json", good(answer="recovered")])
    out = tasks.tools_task("recover", provider)
    assert out["status"] == "succeeded"
    assert out["result"]["answer"] == "recovered"
    assert provider.calls == 2
    assert "Invalid format" in provider.seen_messages[1][-1]["content"]
    assert any(t["event"] == "parser_retry" for t in db.get_traces(out["run_id"]))


@pytest.mark.parametrize("bad_args", [
    {},
    {"query": "   "},
    {"query": "x" * 501},
    {"query": "weather", "unexpected": True},
])
def test_tool_rejects_invalid_arguments(bad_args):
    out = tasks.tools_task("find", FakeProvider([good("lookup", args=bad_args)]))
    assert out["status"] == "failed"
    assert any(t["event"] == "output_quarantined" for t in db.get_traces(out["run_id"]))


def test_tool_step_limit_reached(monkeypatch):
    monkeypatch.setattr(tasks.settings, "max_steps", 2)
    provider = FakeProvider([good("lookup"), good("lookup"), good("lookup")])
    out = tasks.tools_task("loop forever", provider)
    assert out["status"] == "failed"
    assert provider.calls == 2
    assert "step limit" in out["error"].lower()
    assert any(t["event"] == "step_limit_reached" for t in db.get_traces(out["run_id"]))


# --- Task 4: Benchmark ---

def test_benchmark_uses_20_prompts(monkeypatch):
    fake = FakeProvider(["answer"])
    monkeypatch.setattr(tasks, "local", fake)
    monkeypatch.setattr(tasks, "hosted", FakeProvider(configured=False, name="hosted"))
    out = tasks.benchmark()
    assert out["result"]["prompt_count"] == 20
    assert out["result"]["comparison_complete"] is False
    assert len(out["result"]["cases"]) == 20
    summary = out["result"]["summary"]["fake"]
    assert summary["attempted"] == 20
    assert summary["count"] == 20
    assert summary["failed_count"] == 0
    assert summary["quality_pass_rate"] == 1.0
    assert summary["error_rate"] == 0.0
    assert summary["mean_tokens_per_second"] == 400.0
    assert summary["total_input_tokens"] == 240
    assert summary["total_output_tokens"] == 160
    assert any(t["event"] == "benchmark_completed" for t in db.get_traces(out["run_id"]))


def test_benchmark_failure_is_recorded(monkeypatch):
    monkeypatch.setattr(tasks, "local", FakeProvider(fail=True))
    monkeypatch.setattr(tasks, "hosted", FakeProvider(configured=False, name="hosted"))
    out = tasks.benchmark()
    summary = out["result"]["summary"]["fake"]
    assert summary["count"] == 0
    assert summary["failed_count"] == 20
    assert summary["quality_pass_rate"] == 0.0
    assert summary["error_rate"] == 1.0
    assert len([c for c in out["result"]["cases"] if c["status"] == "failed"]) == 20


def test_benchmark_partial_failure_pass_rate_uses_all_attempted(monkeypatch):
    class FlakyProvider(FakeProvider):
        def complete(self, messages, run_id, response_format=None, max_tokens=400):
            self.calls += 1
            if self.calls == 1:
                return {
                    "text": "ok",
                    "latency_ms": 10.0,
                    "input_tokens": 5,
                    "output_tokens": 5,
                    "tokens_per_second": None,
                    "provider": self.name,
                    "model": "flaky-model",
                }
            raise RuntimeError("boom")

    monkeypatch.setattr(tasks, "local", FlakyProvider(name="local"))
    monkeypatch.setattr(tasks, "hosted", FakeProvider(configured=False, name="hosted"))
    out = tasks.benchmark()
    summary = out["result"]["summary"]["local"]
    assert summary["attempted"] == 20
    assert summary["count"] == 1
    assert summary["failed_count"] == 19
    assert summary["quality_pass_rate"] == 0.05
    assert summary["error_rate"] == 0.95
    assert out["result"]["cases"][0]["tokens_per_second"] is None


def test_benchmark_local_and_hosted_with_optional_cost(monkeypatch):
    monkeypatch.setattr(tasks, "local", FakeProvider(["local ok"], name="local"))
    monkeypatch.setattr(tasks, "hosted", FakeProvider(["hosted ok"], name="hosted", configured=True))
    monkeypatch.setenv("HOSTED_INPUT_COST_PER_1M", "0.15")
    monkeypatch.setenv("HOSTED_OUTPUT_COST_PER_1M", "0.60")
    out = tasks.benchmark()
    assert out["result"]["comparison_complete"] is True
    assert len(out["result"]["cases"]) == 40
    assert out["result"]["summary"]["hosted"]["total_cost_usd"] > 0
    assert out["result"]["summary"]["local"]["total_cost_usd"] is None


# --- Task 5: Fallback router ---

def test_router_valid_local_and_unavailable_fallback(monkeypatch):
    monkeypatch.setattr(tasks, "local", FakeProvider([good()], name="local"))
    ok = tasks.router_task("hi")
    assert ok["status"] == "succeeded"
    assert ok["result"]["provider"] == "local"
    assert ok["result"]["fallback"] is False
    assert any(t["event"] == "local_validation_passed" for t in db.get_traces(ok["run_id"]))

    monkeypatch.setattr(tasks, "local", FakeProvider(fail=True, name="local"))
    monkeypatch.setattr(tasks, "hosted", FakeProvider(fail=True, name="hosted", configured=True))
    assert tasks.router_task("hi")["status"] == "failed"


def test_router_falls_back_on_invalid_local_output(monkeypatch):
    monkeypatch.setattr(tasks, "local", FakeProvider(["not json"], name="local"))
    monkeypatch.setattr(tasks, "hosted", FakeProvider([good(answer="from hosted")], name="hosted", configured=True))
    out = tasks.router_task("hi")
    assert out["status"] == "succeeded"
    assert out["result"]["provider"] == "hosted"
    assert out["result"]["fallback"] is True
    events = [t["event"] for t in db.get_traces(out["run_id"])]
    assert "fallback_triggered" in events
    assert "output_validated" in events


def test_router_falls_back_on_empty_local_answer(monkeypatch):
    monkeypatch.setattr(tasks, "local", FakeProvider([good(answer="   ")], name="local"))
    monkeypatch.setattr(tasks, "hosted", FakeProvider([good(answer="fallback answer")], name="hosted", configured=True))
    out = tasks.router_task("hi")
    assert out["status"] == "succeeded"
    assert out["result"]["fallback"] is True


def test_router_fails_cleanly_without_hosted_key(monkeypatch):
    monkeypatch.setattr(tasks, "local", FakeProvider(fail=True, name="local"))
    monkeypatch.setattr(tasks, "hosted", FakeProvider(configured=False, name="hosted"))
    out = tasks.router_task("hi")
    assert out["status"] == "failed"
    assert "not configured" in out["error"].lower()
    assert any(t["event"] == "output_quarantined" for t in db.get_traces(out["run_id"]))


# --- Guardrails & Secret hygiene ---

def test_input_budget_rejected(monkeypatch):
    monkeypatch.setattr(tasks.settings, "max_input_chars", 3)
    out = tasks.json_task("too long", FakeProvider([good()]))
    assert out["status"] == "failed"
    assert any(t["event"] == "budget_rejected" for t in db.get_traces(out["run_id"]))


def test_empty_input_rejected_with_trace():
    out = tasks.json_task("   ", FakeProvider([good()]))
    assert out["status"] == "failed"
    assert any(t["event"] == "input_rejected" for t in db.get_traces(out["run_id"]))


def test_trace_redacts_secrets_and_preserves_token_metrics():
    run_id = "redact-check"
    db.create_run(run_id, "test")
    db.trace(run_id, "sample", {
        "api_key": "must-not-appear",
        "client_secret": "must-not-appear",
        "password": "must-not-appear",
        "authorization": "Bearer xyz",
        "credential": "nope",
        "input_tokens": 10,
        "output_tokens": 20,
        "tokens_per_second": 50.0,
    })
    details = db.get_traces(run_id)[0]["details"]
    for forbidden in ("api_key", "client_secret", "password", "authorization", "credential"):
        assert forbidden not in details
    assert details["input_tokens"] == 10
    assert details["output_tokens"] == 20
    assert details["tokens_per_second"] == 50.0


def test_no_hardcoded_secret_patterns_in_source():
    repo_root = pathlib.Path(__file__).resolve().parent.parent.parent
    pattern = re.compile(r"(sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|xoxb-[A-Za-z0-9-]{20,})")
    checked = 0
    for target in (repo_root / "backend" / "app", repo_root / "frontend" / "src"):
        for path in target.rglob("*"):
            if path.is_file() and path.suffix in {".py", ".ts", ".tsx", ".css"}:
                text = path.read_text(encoding="utf-8")
                checked += 1
                assert not pattern.search(text), f"Potential secret found in {path}"
    assert checked >= 6
