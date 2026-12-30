import json

import pytest

from app import cli, db, grammar, providers, tasks


@pytest.fixture(autouse=True)
def database(tmp_path, monkeypatch):
    monkeypatch.setattr(db.settings, "database_path", str(tmp_path / "grammar_cli.sqlite"))
    db.init_db()


class CapturingProvider:
    def __init__(self, text=None, fail_on_json_schema=False, name="local", configured=True):
        self.text = text or json.dumps({"action": "final", "args": {}, "answer": "valid output"})
        self.fail_on_json_schema = fail_on_json_schema
        self.name = name
        self.configured = configured
        self.calls = []

    def complete(self, messages, run_id, response_format=None, max_tokens=400, extra_body=None):
        self.calls.append({"response_format": response_format, "extra_body": extra_body})
        if self.fail_on_json_schema and response_format and response_format.get("type") == "json_schema":
            raise providers.ProviderError("local call failed: BadRequestError json_schema unsupported")
        return {
            "text": self.text,
            "latency_ms": 12.0,
            "input_tokens": 10,
            "output_tokens": 6,
            "tokens_per_second": 500.0,
            "provider": self.name,
            "model": f"{self.name}-model",
        }


def test_gbnf_grammar_contains_required_rules():
    g = grammar.build_task_output_gbnf()
    for rule in ("root", "action", "args-object", "string", "object", "ws", "final", "lookup"):
        assert rule in g


def test_json_task_gbnf_mode_uses_extra_body_without_response_format():
    provider = CapturingProvider()
    out = tasks.json_task("summarize", provider=provider, constraint_mode="gbnf")
    assert out["status"] == "succeeded"
    assert out["result"]["constraint_mode"] == "gbnf"
    assert provider.calls[0]["response_format"] is None
    assert "grammar" in provider.calls[0]["extra_body"]
    assert "root" in provider.calls[0]["extra_body"]["grammar"]


def test_json_task_degrades_from_json_schema_to_json_object_when_unsupported():
    provider = CapturingProvider(fail_on_json_schema=True)
    out = tasks.json_task("summarize", provider=provider, constraint_mode="json_schema")
    assert out["status"] == "succeeded"
    assert out["result"]["constraint_mode"] == "json_object"
    assert len(provider.calls) == 2
    assert provider.calls[0]["response_format"]["type"] == "json_schema"
    assert provider.calls[1]["response_format"]["type"] == "json_object"
    assert any(t["event"] == "constraint_fallback" for t in db.get_traces(out["run_id"]))


def test_router_falls_back_on_low_confidence_policy(monkeypatch):
    uncertain = json.dumps({"action": "final", "args": {}, "answer": "I am not sure about this fact."})
    confident = json.dumps({"action": "final", "args": {}, "answer": "Verified hosted answer."})
    monkeypatch.setattr(tasks, "local", CapturingProvider(text=uncertain, name="local"))
    monkeypatch.setattr(tasks, "hosted", CapturingProvider(text=confident, name="hosted", configured=True))

    out = tasks.router_task("fact check")
    assert out["status"] == "succeeded"
    assert out["result"]["provider"] == "hosted"
    assert out["result"]["fallback"] is True
    assert out["result"]["fallback_reason"] == "low_confidence_uncertain"
    assert any(t["event"] == "fallback_triggered" and t["details"]["reason"] == "low_confidence_uncertain"
               for t in db.get_traces(out["run_id"]))


def test_budget_rejected_trace_includes_estimated_tokens(monkeypatch):
    monkeypatch.setattr(tasks.settings, "max_input_chars", 20)
    out = tasks.json_task("x" * 40, provider=CapturingProvider())
    assert out["status"] == "failed"
    budget_event = next(t for t in db.get_traces(out["run_id"]) if t["event"] == "budget_rejected")
    assert budget_event["details"]["estimated_tokens"] == 10


def test_benchmark_markdown_table_formatting():
    table = cli.format_benchmark_table({
        "local": {
            "attempted": 20, "count": 19, "failed_count": 1, "error_rate": 0.05,
            "mean_latency_ms": 120.5, "mean_tokens_per_second": 42.1,
            "total_input_tokens": 200, "total_output_tokens": 400,
            "quality_pass_rate": 0.95, "total_cost_usd": None,
        }
    })
    assert "| local | 20 | 19 | 1 | 5.0% | 120.50 | 42.10 | 200/400 | 95.0% | unavailable |" in table


def test_cli_runs_json_gbnf_and_benchmark(monkeypatch, capsys):
    monkeypatch.setattr(tasks, "local", CapturingProvider(name="local"))
    monkeypatch.setattr(tasks, "hosted", CapturingProvider(name="hosted", configured=False))

    assert cli.main(["json", "--goal", "hi", "--constraint-mode", "gbnf"]) == 0
    json_out = json.loads(capsys.readouterr().out)
    assert json_out["result"]["constraint_mode"] == "gbnf"

    assert cli.main(["benchmark"]) == 0
    bench_stdout = capsys.readouterr().out
    assert "| Provider |" in bench_stdout
    assert "| local | 20 | 20 | 0 | 0.0% |" in bench_stdout
