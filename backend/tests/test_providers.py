from types import SimpleNamespace

import pytest

from app import db, providers


@pytest.fixture(autouse=True)
def database(tmp_path, monkeypatch):
    monkeypatch.setattr(db.settings, "database_path", str(tmp_path / "provider.sqlite"))
    db.init_db()


def _fake_response(text="ok", prompt_tokens=10, completion_tokens=5):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=text))],
        usage=SimpleNamespace(prompt_tokens=prompt_tokens, completion_tokens=completion_tokens),
    )


def _install_fake_openai(monkeypatch, outcomes):
    state = {"calls": 0}

    class FakeCompletions:
        def create(self, **kwargs):
            idx = state["calls"]
            state["calls"] += 1
            item = outcomes[min(idx, len(outcomes) - 1)]
            if isinstance(item, Exception):
                raise item
            return item

    class FakeClient:
        def __init__(self, **kwargs):
            self.chat = SimpleNamespace(completions=FakeCompletions())

    monkeypatch.setattr(providers, "OpenAI", FakeClient)
    return state


def test_unconfigured_and_whitespace_key_rejected():
    p = providers.ModelProvider("hosted", "https://api.openai.com/v1", "   ", "gpt-4o-mini")
    assert p.configured is False
    with pytest.raises(providers.ProviderError):
        p.complete([{"role": "user", "content": "hi"}], "r1")


def test_transient_error_retries_with_backoff_and_succeeds(monkeypatch):
    monkeypatch.setattr(providers.settings, "max_retries", 2)
    monkeypatch.setattr(providers.time, "sleep", lambda _: None)
    state = _install_fake_openai(monkeypatch, [ConnectionError("connection reset"), _fake_response("done")])
    db.create_run("retry-ok", "test")

    p = providers.ModelProvider("local", "http://localhost:11434/v1", "ollama", "qwen2.5:7b-instruct")
    info = p.complete([{"role": "user", "content": "hi"}], "retry-ok")

    assert info["text"] == "done"
    assert info["attempt"] == 2
    assert state["calls"] == 2
    events = [t["event"] for t in db.get_traces("retry-ok")]
    assert "retry_scheduled" in events
    assert "provider_call_succeeded" in events


def test_retry_cap_is_enforced_and_timeout_event_logged(monkeypatch):
    monkeypatch.setattr(providers.settings, "max_retries", 2)
    monkeypatch.setattr(providers.time, "sleep", lambda _: None)
    state = _install_fake_openai(monkeypatch, [TimeoutError()])
    db.create_run("timeout-run", "test")

    p = providers.ModelProvider("local", "http://localhost:11434/v1", "ollama", "qwen2.5:7b-instruct")
    with pytest.raises(providers.ProviderError):
        p.complete([{"role": "user", "content": "hi"}], "timeout-run")

    assert state["calls"] == 3
    events = [t["event"] for t in db.get_traces("timeout-run")]
    assert events.count("retry_scheduled") == 2
    assert events[-1] == "timeout"


def test_non_transient_error_not_retried(monkeypatch):
    monkeypatch.setattr(providers.settings, "max_retries", 2)
    state = _install_fake_openai(monkeypatch, [ValueError("bad request")])
    db.create_run("bad-req", "test")

    p = providers.ModelProvider("local", "http://localhost:11434/v1", "ollama", "qwen2.5:7b-instruct")
    with pytest.raises(providers.ProviderError):
        p.complete([{"role": "user", "content": "hi"}], "bad-req")

    assert state["calls"] == 1
    events = [t["event"] for t in db.get_traces("bad-req")]
    assert "retry_scheduled" not in events
    assert events[-1] == "provider_call_failed"


def test_missing_usage_sets_none_tokens_per_second(monkeypatch):
    resp = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="hi"))], usage=None)
    _install_fake_openai(monkeypatch, [resp])
    db.create_run("no-usage", "test")

    p = providers.ModelProvider("local", "http://localhost:11434/v1", "ollama", "qwen2.5:7b-instruct")
    info = p.complete([{"role": "user", "content": "hi"}], "no-usage")
    assert info["input_tokens"] is None
    assert info["output_tokens"] is None
    assert info["tokens_per_second"] is None
