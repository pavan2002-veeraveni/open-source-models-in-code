import json

import pytest
from fastapi.testclient import TestClient

from app import db, main, tasks


class FakeProvider:
    name = "local"
    configured = True

    def __init__(self, text):
        self.text = text

    def complete(self, messages, run_id, response_format=None, max_tokens=400):
        return {
            "text": self.text,
            "latency_ms": 15.0,
            "input_tokens": 8,
            "output_tokens": 4,
            "tokens_per_second": 266.7,
            "provider": "local",
            "model": "fake-local",
        }


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db.settings, "database_path", str(tmp_path / "api.sqlite"))
    monkeypatch.setattr(tasks, "local", FakeProvider(json.dumps({"action": "final", "args": {}, "answer": "ok"})))
    monkeypatch.setattr(tasks, "hosted", FakeProvider(json.dumps({"action": "final", "args": {}, "answer": "ok"})))
    with TestClient(main.app) as c:
        yield c


def test_health_and_tasks_endpoints(client):
    health = client.get("/api/v1/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert "api_key" not in json.dumps(body).lower()

    task_list = client.get("/api/v1/tasks")
    assert task_list.status_code == 200
    assert len(task_list.json()) == 5


@pytest.mark.parametrize("path,payload", [
    ("/api/v1/tasks/local-serving/run", {"goal": "hello"}),
    ("/api/v1/tasks/json/run", {"goal": "hello"}),
    ("/api/v1/tasks/tools/run", {"goal": "hello"}),
    ("/api/v1/tasks/router/run", {"goal": "hello"}),
    ("/api/v1/benchmarks/run", None),
])
def test_all_task_routes_and_trace_retrieval(client, path, payload):
    resp = client.post(path, json=payload) if payload is not None else client.post(path)
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "succeeded"
    run_id = data["run_id"]

    run_resp = client.get(f"/api/v1/runs/{run_id}")
    assert run_resp.status_code == 200
    assert run_resp.json()["id"] == run_id

    traces_resp = client.get(f"/api/v1/runs/{run_id}/traces")
    assert traces_resp.status_code == 200
    assert isinstance(traces_resp.json(), list)
    assert len(traces_resp.json()) >= 1


def test_missing_run_returns_404_and_empty_goal_returns_422(client):
    assert client.get("/api/v1/runs/does-not-exist").status_code == 404
    assert client.get("/api/v1/runs/does-not-exist/traces").status_code == 404
    assert client.post("/api/v1/tasks/json/run", json={"goal": ""}).status_code == 422


def test_oversized_goal_is_traced_as_budget_rejected(client):
    resp = client.post("/api/v1/tasks/json/run", json={"goal": "a" * 12001})
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "failed"
    traces = client.get(f"/api/v1/runs/{data['run_id']}/traces").json()
    assert any(t["event"] == "budget_rejected" for t in traces)
