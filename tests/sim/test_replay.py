"""Tests for synthetic replayer using fake clock and fake database connection."""

from __future__ import annotations

import threading
import time
from datetime import timedelta

from netmon.sim.generate import Dataset, LabelRow, SampleRow, generate
from netmon.sim.replay import load_history, reset_run, stream


class _FakeCursor:
    def __init__(self, log: list[tuple[str, object]]) -> None:
        self.log = log

    def __enter__(self) -> _FakeCursor:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def execute(self, sql: str, params: object = None) -> None:
        self.log.append((" ".join(sql.split()), params))

    def executemany(self, sql: str, seq: list[object]) -> None:
        normalized = " ".join(sql.split())
        for params in seq:
            self.log.append((normalized, params))


class _FakeConn:
    def __init__(self) -> None:
        self.queries: list[tuple[str, object]] = []
        self.commits = 0

    def cursor(self) -> _FakeCursor:
        return _FakeCursor(self.queries)

    def commit(self) -> None:
        self.commits += 1


class _FakeClock:
    def __init__(self) -> None:
        self.now = 100.0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, dt: float) -> None:
        self.sleeps.append(dt)
        self.now += dt


def _tiny_dataset() -> Dataset:
    ds = generate("demo", seed=7)
    # Keep last 2 history samples and first 6 test samples for fast, exact verification.
    t0 = ds.test_start
    samples = [
        SampleRow(time=t0 - timedelta(minutes=2), util=0.2, bps=20_000_000.0),
        SampleRow(time=t0 - timedelta(minutes=1), util=0.21, bps=21_000_000.0),
    ] + [
        SampleRow(time=t0 + timedelta(minutes=i), util=0.3 + 0.01 * i, bps=(0.3 + 0.01 * i) * 1e8)
        for i in range(6)
    ]
    labels = [
        LabelRow(kind="ramp", start_time=t0 + timedelta(minutes=2), end_time=t0 + timedelta(minutes=5)),
        LabelRow(kind="saturation", start_time=t0 + timedelta(minutes=4), end_time=t0 + timedelta(minutes=6)),
    ]
    flows = [
        {
            "time": s.time,
            "octets": 1000,
            "packets": 1,
            "src_host": "192.0.2.10",
            "dst_host": "198.51.100.10",
            "proto": 6,
            "dst_port": 443,
        }
        for s in samples
        if s.time >= t0
    ]
    return Dataset(
        run_id="demo-7",
        seed=7,
        scenario="demo",
        link_id="uplink-sim",
        interval_s=60,
        capacity_bps=100_000_000.0,
        test_start=t0,
        synthetic=True,
        samples=samples,
        labels=labels,
        flows=flows,
    )


def test_reset_and_load_history_single_transaction() -> None:
    conn = _FakeConn()
    ds = _tiny_dataset()

    reset_run(conn, ds.run_id)
    assert conn.commits == 1
    delete_tables = [q[0].split()[2] for q in conn.queries if q[0].startswith("DELETE FROM")]
    assert delete_tables == ["link_samples", "uplink_flows", "forecasts", "alerts", "labels", "runs"]

    conn.queries.clear()
    load_history(conn, ds)
    assert conn.commits == 2
    sample_inserts = [q for q in conn.queries if q[0].startswith("INSERT INTO link_samples")]
    assert len(sample_inserts) == 2
    assert all(q[1][0] < ds.test_start for q in sample_inserts)


def test_stream_keeps_order_and_releases_labels_on_time() -> None:
    conn = _FakeConn()
    fc = _FakeClock()
    ds = _tiny_dataset()

    stream(conn, ds, speed=60.0, clock=fc.clock, sleep=fc.sleep)

    # speed=60 -> 1 data minute per 1 wall second; 6 samples -> 5 sleeps of ~1.0 s.
    assert len(fc.sleeps) == 5
    assert all(abs(dt - 1.0) < 1e-9 for dt in fc.sleeps)

    inserted_sample_times = [
        q[1][0] for q in conn.queries if q[0].startswith("INSERT INTO link_samples")
    ]
    assert inserted_sample_times == sorted(inserted_sample_times)
    assert len(inserted_sample_times) == 6

    # Verify each label was inserted after the sample at or after its start_time.
    label_events = [
        (idx, q[1][2], q[1][3])
        for idx, q in enumerate(conn.queries)
        if q[0].startswith("INSERT INTO labels")
    ]
    assert len(label_events) == 2
    for q_idx, kind, start_time in label_events:
        prior_samples = [
            q[1][0]
            for q in conn.queries[:q_idx]
            if q[0].startswith("INSERT INTO link_samples")
        ]
        assert prior_samples[-1] == start_time


def test_stream_stops_promptly_on_stop_event() -> None:
    conn = _FakeConn()
    ds = _tiny_dataset()
    stop_event = threading.Event()

    def _stop_soon() -> None:
        time.sleep(0.05)
        stop_event.set()

    t = threading.Thread(target=_stop_soon, daemon=True)
    t0 = time.monotonic()
    t.start()
    stream(conn, ds, speed=1.0, stop_event=stop_event)
    elapsed = time.monotonic() - t0
    t.join(timeout=1.0)

    # Without stop_event, speed=1.0 over 5 minutes would take 300 s.
    assert elapsed < 1.0
    inserted = [q for q in conn.queries if q[0].startswith("INSERT INTO link_samples")]
    assert len(inserted) == 1
