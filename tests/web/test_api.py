"""FastAPI endpoint tests backed by fixtures/tiny/ via an in-memory DB stub."""

from __future__ import annotations

import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

import netmon.db as db_mod
import netmon.sim.replay as replay_mod
from netmon.web.app import create_app
from tests.web.seed_fixtures import FixtureBundle, build_fixture_bundle


class FakeCursor:
    def __init__(self, bundle: FixtureBundle) -> None:
        self._bundle = bundle
        self._rows: list[tuple[Any, ...]] = []

    def __enter__(self) -> FakeCursor:
        return self

    def __exit__(self, *args: Any) -> None:
        return None

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        q = " ".join(sql.split())
        if q == "SELECT 1":
            self._rows = [(1,)]
        elif q.startswith("SELECT r.run_id, r.source"):
            links_by_id = {lk["link_id"]: lk for lk in self._bundle.links}
            out = []
            for r in sorted(self._bundle.runs, key=lambda x: x["started_at"], reverse=True):
                rid = r["run_id"]
                run_samples = [s for s in self._bundle.samples if s["run_id"] == rid]
                default_link = "uplink-live" if r["source"] == "live" else "uplink-sim"
                link_id = run_samples[0]["link_id"] if run_samples else default_link
                lk = links_by_id.get(link_id, {})
                cap = lk.get("capacity_bps", 10_000_000.0 if r["source"] == "live" else 100_000_000.0)
                iv = lk.get("interval_s", 15 if r["source"] == "live" else 60)
                latest = max((s["time"] for s in run_samples), default=None)
                out.append(
                    (
                        rid,
                        r["source"],
                        r["seed"],
                        r["replay_start"],
                        r["started_at"],
                        link_id,
                        cap,
                        iv,
                        len(run_samples),
                        latest,
                    )
                )
            self._rows = out
        elif q.startswith("SELECT source, replay_start FROM runs WHERE run_id = %s"):
            rid = params[0]
            found = [r for r in self._bundle.runs if r["run_id"] == rid]
            self._rows = [(found[0]["source"], found[0]["replay_start"])] if found else []
        elif q.startswith("SELECT capacity_bps, interval_s FROM links WHERE link_id = %s"):
            lid = params[0]
            found = [lk for lk in self._bundle.links if lk["link_id"] == lid]
            self._rows = [(found[0]["capacity_bps"], found[0]["interval_s"])] if found else []
        elif "FROM link_samples WHERE run_id = %s AND link_id = %s AND time >= %s" in q:
            rid, lid, lower, limit = params
            matching = sorted(
                (s for s in self._bundle.samples if s["run_id"] == rid and s["link_id"] == lid and s["time"] >= lower),
                key=lambda s: s["time"],
            )[:limit]
            self._rows = [(s["time"], s["util"], s["bps"]) for s in matching]
        elif "FROM link_samples WHERE run_id = %s AND link_id = %s ORDER BY time DESC" in q:
            rid, lid, limit = params
            matching = sorted(
                (s for s in self._bundle.samples if s["run_id"] == rid and s["link_id"] == lid),
                key=lambda s: s["time"],
                reverse=True,
            )[:limit]
            matching.reverse()
            self._rows = [(s["time"], s["util"], s["bps"]) for s in matching]
        elif q.startswith("SELECT DISTINCT ON (method) method, made_at FROM forecasts"):
            rid, lid = params
            latest: dict[str, datetime] = {}
            for fc in self._bundle.forecasts:
                if fc["run_id"] == rid and fc["link_id"] == lid:
                    m = fc["method"]
                    if m not in latest or fc["made_at"] > latest[m]:
                        latest[m] = fc["made_at"]
            self._rows = sorted(latest.items(), key=lambda x: x[0])
        elif q.startswith("SELECT horizon, target_time, util_pred, util_low, util_high FROM forecasts"):
            rid, lid, method, made_at = params
            pts = sorted(
                (
                    fc
                    for fc in self._bundle.forecasts
                    if fc["run_id"] == rid
                    and fc["link_id"] == lid
                    and fc["method"] == method
                    and fc["made_at"] == made_at
                ),
                key=lambda fc: fc["horizon"],
            )
            self._rows = [
                (p["horizon"], p["target_time"], p["util_pred"], p.get("util_low"), p.get("util_high"))
                for p in pts
            ]
        elif q.startswith("SELECT kind, start_time, end_time FROM labels"):
            rid, lid = params
            lbs = sorted(
                (lb for lb in self._bundle.labels if lb["run_id"] == rid and lb["link_id"] == lid),
                key=lambda lb: lb["start_time"],
            )
            self._rows = [(lb["kind"], lb["start_time"], lb["end_time"]) for lb in lbs]
        elif q.startswith("SELECT run_id, link_id, method, kind, raised_at, cleared_at, eta, value, detail FROM alerts"):
            rid = params[0]
            lid = params[1] if len(params) > 1 else None
            als = sorted(
                (a for a in self._bundle.alerts if a["run_id"] == rid and (lid is None or a["link_id"] == lid)),
                key=lambda a: a["raised_at"],
            )
            self._rows = [
                (
                    a["run_id"],
                    a["link_id"],
                    a["method"],
                    a["kind"],
                    a["raised_at"],
                    a["cleared_at"],
                    a["eta"],
                    a["value"],
                    a["detail"],
                )
                for a in als
            ]
        elif q.startswith("SELECT COALESCE(SUM(octets), 0)::bigint FROM uplink_flows"):
            rid, start, end = params
            total = sum(fl["octets"] for fl in self._bundle.flows if fl["run_id"] == rid and start <= fl["time"] <= end)
            self._rows = [(total,)]
        elif q.startswith("SELECT COALESCE("):
            rid = params[0]
            s_max = max((s["time"] for s in self._bundle.samples if s["run_id"] == rid), default=None)
            f_max = max((fl["time"] for fl in self._bundle.flows if fl["run_id"] == rid), default=None)
            self._rows = [(s_max or f_max,)]
        elif q.startswith("SELECT host(src_host) AS src_host"):
            rid, start, end, limit = params
            agg: dict[tuple[str, str, int, int], list[int]] = {}
            for fl in self._bundle.flows:
                if fl["run_id"] == rid and start <= fl["time"] <= end:
                    key = (fl["src_host"], fl["dst_host"], fl["proto"], fl["dst_port"])
                    entry = agg.setdefault(key, [0, 0])
                    entry[0] += fl["octets"]
                    entry[1] += fl["packets"]
            ranked = sorted(agg.items(), key=lambda x: x[1][0], reverse=True)[:limit]
            self._rows = [(k[0], k[1], k[2], k[3], v[0], v[1]) for k, v in ranked]
        elif q.startswith("SELECT COUNT(*) FROM eval_results"):
            self._rows = [(len(self._bundle.eval_results),)]
        elif q.startswith("INSERT INTO eval_results"):
            method, metric, scope, value = params
            if not any(
                r["method"] == method and r["metric"] == metric and r["scope"] == scope
                for r in self._bundle.eval_results
            ):
                self._bundle.eval_results.append(
                    {"method": method, "metric": metric, "scope": scope, "value": value}
                )
            self._rows = []
        elif q.startswith("SELECT method, metric, scope, value FROM eval_results"):
            rows = sorted(self._bundle.eval_results, key=lambda r: (r["scope"], r["metric"], r["method"]))
            self._rows = [(r["method"], r["metric"], r["scope"], r["value"]) for r in rows]
        elif q.startswith("DELETE FROM "):
            table = q.split()[2]
            rid = params[0]
            if table == "link_samples":
                self._bundle.samples = [s for s in self._bundle.samples if s["run_id"] != rid]
            elif table == "uplink_flows":
                self._bundle.flows = [fl for fl in self._bundle.flows if fl["run_id"] != rid]
            elif table == "forecasts":
                self._bundle.forecasts = [fc for fc in self._bundle.forecasts if fc["run_id"] != rid]
            elif table == "alerts":
                self._bundle.alerts = [a for a in self._bundle.alerts if a["run_id"] != rid]
            elif table == "labels":
                self._bundle.labels = [lb for lb in self._bundle.labels if lb["run_id"] != rid]
            elif table == "runs":
                self._bundle.runs = [r for r in self._bundle.runs if r["run_id"] != rid]
            self._rows = []
        else:
            raise AssertionError(f"Unexpected SQL in test stub: {q}")

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._rows[0] if self._rows else None

    def fetchall(self) -> list[tuple[Any, ...]]:
        return list(self._rows)

    def executemany(self, sql: str, seq_of_params: list[tuple[Any, ...]]) -> None:
        for params in seq_of_params:
            self.execute(sql, params)


class FakeConn:
    def __init__(self, bundle: FixtureBundle) -> None:
        self._bundle = bundle
        self.committed = False

    def __enter__(self) -> FakeConn:
        return self

    def __exit__(self, *args: Any) -> None:
        return None

    def cursor(self) -> FakeCursor:
        return FakeCursor(self._bundle)

    def commit(self) -> None:
        self.committed = True


def _make_client(monkeypatch: Any) -> tuple[TestClient, FixtureBundle]:
    bundle = build_fixture_bundle(now=datetime(2026, 1, 3, 14, 38, 0, tzinfo=UTC))
    monkeypatch.setattr(db_mod, "connect", lambda: FakeConn(bundle))
    return TestClient(create_app()), bundle


def test_health_and_runs_with_seeded_bundle(monkeypatch: Any) -> None:
    client, _ = _make_client(monkeypatch)

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["db"] == "ok"

    runs_resp = client.get("/api/runs")
    assert runs_resp.status_code == 200
    runs = runs_resp.json()["runs"]
    assert [r["run_id"] for r in runs] == ["demo-7", "live", "tiny-0"]
    assert runs[0]["capacity_bps"] == 100_000_000.0
    assert runs[1]["source"] == "live"
    assert runs[2]["sample_count"] == 4320


def test_series_synthetic_and_history_and_404(monkeypatch: Any) -> None:
    client, _ = _make_client(monkeypatch)

    resp = client.get("/api/series", params={"run_id": "demo-7"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["synthetic"] is True
    assert body["sat_threshold"] == 0.95
    assert body["samples"][0]["time"] == "2026-01-03T00:00:00Z"
    assert body["samples"][-1]["time"] == "2026-01-03T14:38:00Z"
    assert "forecast" in body["forecasts"]
    pts = body["forecasts"]["forecast"]["points"]
    assert len(pts) == 3
    assert pts[0]["util_low"] == 0.912
    assert pts[0]["util_high"] == 0.996
    assert pts[0]["util_low"] <= pts[0]["util_pred"] <= pts[0]["util_high"]
    assert pts[2]["util_high"] - pts[2]["util_low"] >= pts[0]["util_high"] - pts[0]["util_low"]
    lin_pts = body["forecasts"]["linear"]["points"]
    assert lin_pts[0]["util_low"] == lin_pts[0]["util_pred"] == lin_pts[0]["util_high"]
    assert body["labels"][0]["kind"] == "ramp"

    with_hist = client.get("/api/series", params={"run_id": "tiny-0", "include_history": "true", "limit": 5000})
    assert with_hist.status_code == 200
    assert len(with_hist.json()["samples"]) == 4320

    missing = client.get("/api/series", params={"run_id": "does-not-exist"})
    assert missing.status_code == 404

    bad_since = client.get("/api/series", params={"run_id": "demo-7", "since": "not-a-timestamp"})
    assert bad_since.status_code == 422


def test_alerts_talkers_and_eval(monkeypatch: Any) -> None:
    client, _ = _make_client(monkeypatch)

    alerts = client.get("/api/alerts", params={"run_id": "tiny-0"}).json()
    assert set(alerts["by_method"].keys()) == {
        "forecast",
        "linear",
        "thr80_1",
        "thr80_5",
        "thr90_1",
        "thr90_5",
        "robust_z",
    }
    assert alerts["by_method"]["forecast"][0]["eta"] == "2026-01-03T14:53:00Z"

    talkers = client.get("/api/talkers", params={"run_id": "demo-7", "minutes": 15, "limit": 3}).json()
    assert talkers["as_of"] == "2026-01-03T14:38:00Z"
    assert len(talkers["talkers"]) == 3
    assert talkers["talkers"][0]["src_host"] == "192.0.2.200"
    assert talkers["talkers"][0]["dst_port"] == 873
    # Share denominator covers all flows in window, so top-3 share sum < 1.0 when > 3 talkers exist
    assert 0.5 < sum(t["share"] for t in talkers["talkers"]) < 1.0

    ev = client.get("/api/eval").json()
    assert ev["synthetic"] is True
    assert any(r["method"] == "forecast" and r["metric"] == "median_lead_min" and r["scope"] == "ramp" for r in ev["rows"])


def test_replay_lifecycle_and_reset_and_db_503(monkeypatch: Any) -> None:
    client, bundle = _make_client(monkeypatch)

    started = threading.Event()
    stopped = threading.Event()

    def fake_run_replay(scenario: str, seed: int, speed: float, stop_event: threading.Event) -> None:
        started.set()
        stop_event.wait(timeout=2.0)
        stopped.set()

    monkeypatch.setattr(replay_mod, "run_replay", fake_run_replay)

    r_start = client.post("/api/replay/start", json={"scenario": "demo", "seed": 7, "speed": 600.0})
    assert r_start.status_code == 200
    assert started.wait(timeout=1.0)
    assert client.get("/api/replay/status").json()["run_id"] == "demo-7"

    r_reset = client.post("/api/replay/reset", json={"run_id": "demo-7"})
    assert r_reset.status_code == 200
    assert stopped.wait(timeout=1.0)
    assert r_reset.json() == {"reset": True, "run_id": "demo-7", "running": False}
    assert all(r["run_id"] != "demo-7" for r in bundle.runs)

    # DB unavailable returns 503 for data endpoints and 200 unavailable for /api/health
    def down() -> None:
        raise RuntimeError("db down")

    monkeypatch.setattr(db_mod, "connect", down)
    assert client.get("/api/health").json()["db"] == "unavailable"
    assert client.get("/api/runs").status_code == 503
    assert client.get("/api/eval").status_code == 503


def test_spa_static_fallback(monkeypatch: Any, tmp_path: Path) -> None:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<html><body>netmon spa</body></html>", encoding="utf-8")
    (tmp_path / "assets" / "app.js").write_text("console.log('ok')", encoding="utf-8")
    monkeypatch.setenv("NETMON_WEB_DIST", str(tmp_path))

    client, _ = _make_client(monkeypatch)
    root = client.get("/")
    assert root.status_code == 200
    assert "netmon spa" in root.text

    spa = client.get("/evaluation")
    assert spa.status_code == 200
    assert "netmon spa" in spa.text

    api_404 = client.get("/api/unknown")
    assert api_404.status_code == 404


def test_startup_loads_eval_csv_when_empty_and_params_endpoint(monkeypatch: Any, tmp_path: Path) -> None:
    bundle = build_fixture_bundle(now=datetime(2026, 1, 3, 14, 38, 0, tzinfo=UTC))
    bundle.eval_results.clear()
    csv_file = tmp_path / "eval_metrics.csv"
    csv_file.write_text(
        "method,metric,scope,value\n"
        "forecast,median_lead_min,ramp,22.500000\n"
        "forecast,median_lead_min,step,\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(db_mod, "connect", lambda: FakeConn(bundle))
    monkeypatch.setenv("NETMON_EVAL_CSV", str(csv_file))

    with TestClient(create_app()) as client:
        ev = client.get("/api/eval")
        assert ev.status_code == 200
        rows = ev.json()["rows"]
        assert len(rows) == 2
        assert {"method": "forecast", "metric": "median_lead_min", "scope": "ramp", "value": 22.5} in rows
        assert {"method": "forecast", "metric": "median_lead_min", "scope": "step", "value": None} in rows

        params_resp = client.get("/api/params")
        assert params_resp.status_code == 200
        p = params_resp.json()
        assert "synthetic" in p and "live" in p
        assert p["synthetic"]["interval_s"] == 60
        assert p["live"]["interval_s"] == 15
