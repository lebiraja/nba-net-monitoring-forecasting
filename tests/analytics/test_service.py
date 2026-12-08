"""Tests for netmon.analytics.service.run_once idempotency and state rebuilds."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import numpy as np

from netmon.analytics.service import run_once
from netmon.contracts import EPOCH_HISTORY, EPOCH_TEST


class FakeDB:
    """Minimal in-memory SQL store supporting the queries issued by run_once."""

    def __init__(self) -> None:
        self.links: dict[str, dict[str, Any]] = {}
        self.runs: dict[str, dict[str, Any]] = {}
        self.link_samples: list[tuple[datetime, str, str, float, float]] = []
        self.forecasts: dict[tuple, tuple] = {}
        self.alerts: dict[tuple, dict[str, Any]] = {}
        self.commits = 0

    def cursor(self) -> FakeCursor:
        return FakeCursor(self)

    def commit(self) -> None:
        self.commits += 1


class FakeCursor:
    def __init__(self, db: FakeDB) -> None:
        self.db = db
        self._rows: list[tuple] = []

    def __enter__(self) -> FakeCursor:
        return self

    def __exit__(self, *args: Any) -> bool:
        return False

    def execute(self, sql: str, params: tuple = ()) -> None:
        norm = " ".join(sql.split())
        if "FROM link_samples ls JOIN runs r" in norm:
            pairs: dict[tuple[str, str], tuple] = {}
            for _, run_id, link_id, _, _ in self.db.link_samples:
                if run_id not in self.db.runs:
                    continue
                run = self.db.runs[run_id]
                link = self.db.links.get(link_id, {})
                source = link.get("source", run["source"])
                pairs[(run_id, link_id)] = (
                    run_id,
                    link_id,
                    run["started_at"],
                    run["replay_start"],
                    source,
                )
            self._rows = [pairs[k] for k in sorted(pairs)]
        elif "SELECT time, util FROM link_samples" in norm:
            run_id, link_id = params[0], params[1]
            rows = [
                (t, u)
                for (t, r, l, _, u) in self.db.link_samples
                if r == run_id and l == link_id
            ]
            if "AND time < %s" in norm:
                bound = params[2]
                rows = [r for r in rows if r[0] < bound]
            elif "AND time > %s" in norm:
                bound = params[2]
                rows = [r for r in rows if r[0] > bound]
            elif "AND time >= %s" in norm:
                bound = params[2]
                rows = [r for r in rows if r[0] >= bound]
            rows.sort(key=lambda r: r[0])
            self._rows = rows
        elif norm.startswith("INSERT INTO forecasts"):
            made_at, run_id, link_id, method, horizon, target_time, util_pred, util_low, util_high = params
            self.db.forecasts[(run_id, link_id, method, horizon, made_at)] = (
                made_at,
                run_id,
                link_id,
                method,
                horizon,
                target_time,
                util_pred,
                util_low,
                util_high,
            )
            self._rows = []
        elif norm.startswith("INSERT INTO alerts"):
            run_id, link_id, method, kind, raised_at, eta, value, detail_json = params
            key = (run_id, link_id, method, raised_at, kind)
            existing = self.db.alerts.get(key)
            self.db.alerts[key] = {
                "run_id": run_id,
                "link_id": link_id,
                "method": method,
                "kind": kind,
                "raised_at": raised_at,
                "cleared_at": existing["cleared_at"] if existing else None,
                "eta": eta,
                "value": value,
                "detail": json.loads(detail_json),
            }
            self._rows = []
        elif norm.startswith("UPDATE alerts SET cleared_at"):
            cleared_at, run_id, link_id, method, raised_at, kind = params
            key = (run_id, link_id, method, raised_at, kind)
            if key in self.db.alerts:
                self.db.alerts[key]["cleared_at"] = cleared_at
            self._rows = []
        else:
            raise AssertionError(f"Unexpected SQL: {norm}")

    def fetchall(self) -> list[tuple]:
        return list(self._rows)


def _populate_synthetic_db(db: FakeDB) -> None:
    db.links["uplink-sim"] = {"source": "synthetic"}
    db.runs["demo-7"] = {
        "source": "synthetic",
        "replay_start": EPOCH_TEST,
        "started_at": datetime(2026, 2, 1, 10, 0, tzinfo=UTC),
    }
    # 2 days history
    for i in range(2 * 1440):
        t = EPOCH_HISTORY + timedelta(minutes=i)
        u = 0.325 - 0.225 * float(np.cos(2.0 * np.pi * ((i % 1440) - 180) / 1440.0))
        db.link_samples.append((t, "demo-7", "uplink-sim", u * 1e8, u))

    # Test day: 120 samples with a steep ramp from 0.5 to 1.0 then drop back down.
    for i in range(120):
        t = EPOCH_TEST + timedelta(minutes=i)
        base = 0.325 - 0.225 * float(np.cos(2.0 * np.pi * (i - 180) / 1440.0))
        if 30 <= i < 80:
            u = min(1.0, base + (i - 29) / 50.0 * (1.0 - base))
        else:
            u = base
        db.link_samples.append((t, "demo-7", "uplink-sim", u * 1e8, u))


def test_run_once_idempotent_and_clears_and_rebuilds() -> None:
    db = FakeDB()
    _populate_synthetic_db(db)

    state: dict = {}
    n1 = run_once(db, state)
    assert n1 == 120
    assert db.commits == 1
    forecasts_snapshot = dict(db.forecasts)
    alerts_snapshot = {k: dict(v) for k, v in db.alerts.items()}
    assert len(forecasts_snapshot) > 0
    assert any(
        row[3] == "forecast" and row[7] is not None and row[8] is not None and row[7] <= row[6] <= row[8]
        for row in forecasts_snapshot.values()
    )
    assert any(a["method"] == "forecast" and a["cleared_at"] is not None for a in alerts_snapshot.values())

    # Second call with no new samples does nothing.
    n2 = run_once(db, state)
    assert n2 == 0
    assert db.forecasts == forecasts_snapshot
    assert db.alerts == alerts_snapshot

    # Restarting analyzer with empty state against populated DB produces identical rows.
    fresh_state: dict = {}
    n3 = run_once(db, fresh_state)
    assert n3 == 120
    assert db.forecasts == forecasts_snapshot
    assert db.alerts == alerts_snapshot

    # Resetting replay (started_at changes) rebuilds state and reprocesses cleanly.
    db.runs["demo-7"]["started_at"] = datetime(2026, 2, 1, 11, 0, tzinfo=UTC)
    n4 = run_once(db, fresh_state)
    assert n4 == 120
    assert db.forecasts == forecasts_snapshot


def test_run_once_live_run_no_history() -> None:
    db = FakeDB()
    db.links["uplink-live"] = {"source": "live"}
    db.runs["live"] = {
        "source": "live",
        "replay_start": None,
        "started_at": datetime(2026, 2, 1, 12, 0, tzinfo=UTC),
    }
    for i in range(20):
        t = EPOCH_TEST + timedelta(seconds=15 * i)
        u = 0.2 + 0.04 * i
        db.link_samples.append((t, "live", "uplink-live", min(1.0, u) * 1e7, min(1.0, u)))

    state: dict = {}
    processed = run_once(db, state)
    assert processed == 20
    assert len(db.forecasts) > 0
    # Empty profile -> robust_z stays silent on live path.
    assert not any(a["method"] == "robust_z" for a in db.alerts.values())
