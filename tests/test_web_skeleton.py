"""Smoke tests for the FastAPI web skeleton and replay control thread."""

from __future__ import annotations

import threading

from fastapi.testclient import TestClient

import netmon.sim.replay as replay_mod
from netmon.web.app import create_app


def test_health_without_db(monkeypatch) -> None:
    def boom():
        raise RuntimeError("no db")

    monkeypatch.setattr("netmon.db.connect", boom)
    client = TestClient(create_app())
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["db"] == "unavailable"
    assert body["replay"]["running"] is False


def test_replay_start_stop_monkeypatched(monkeypatch) -> None:
    started = threading.Event()
    stopped = threading.Event()
    seen: list[tuple[str, int, float]] = []

    def fake_run_replay(scenario: str, seed: int, speed: float, stop_event: threading.Event) -> None:
        seen.append((scenario, seed, speed))
        started.set()
        stop_event.wait(timeout=2.0)
        stopped.set()

    monkeypatch.setattr(replay_mod, "run_replay", fake_run_replay)
    client = TestClient(create_app())

    r1 = client.post("/api/replay/start", json={"scenario": "demo", "seed": 7, "speed": 600.0})
    assert r1.status_code == 200
    assert started.wait(timeout=1.0)
    assert seen == [("demo", 7, 600.0)]

    r2 = client.post("/api/replay/stop")
    assert r2.status_code == 200
    assert stopped.wait(timeout=1.0)
    assert r2.json()["running"] is False
