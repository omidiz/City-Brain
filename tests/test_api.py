import time

import pytest
from fastapi.testclient import TestClient

from citybrain.app import api


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(api, "baseline_run", lambda: None)
    monkeypatch.setattr(api, "simulate_payload", lambda s, p: {"scenario": s.model_dump()})
    api.jobs.clear()
    api.by_key.clear()
    return TestClient(api.app)


def wait(client, run_id):
    for _ in range(100):
        job = client.get(f"/api/runs/{run_id}").json()
        if job["status"] in ("done", "failed"):
            return job
        time.sleep(0.02)
    raise AssertionError("run never finished")


def test_run_lifecycle_and_reuse(client):
    body = {"school_shift_min": 30}
    first = client.post("/api/runs", json=body)
    assert first.status_code == 202
    job = wait(client, first.json()["id"])
    assert job["status"] == "done" and job["result"]["scenario"]["school_shift_min"] == 30
    assert client.post("/api/runs", json=body).json() == first.json()


@pytest.mark.parametrize("body", [
    {"school_shift_min": 500}, {"unknown": 1}, {"closed_roads": [99999]},
    {"headways_min": {"B1": 0}},
])
def test_bad_scenarios_are_rejected(client, body):
    assert client.post("/api/runs", json=body).status_code == 422


def test_failures_are_reported_and_can_be_retried(client, monkeypatch):
    def fail(*_):
        raise RuntimeError("boom")

    monkeypatch.setattr(api, "simulate_payload", fail)
    run = client.post("/api/runs", json={}).json()["id"]
    assert wait(client, run)["status"] == "failed"
    monkeypatch.setattr(api, "simulate_payload", lambda s, p: {})
    assert client.post("/api/runs", json={}).json()["id"] != run


def test_unknown_run_is_404(client):
    assert client.get("/api/runs/nope").status_code == 404
