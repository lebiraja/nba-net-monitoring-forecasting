"""Time-accelerated synthetic dataset replay into TimescaleDB."""

from __future__ import annotations

import threading
import time
from collections import defaultdict
from collections.abc import Callable
from typing import Any

from netmon.db import connect
from netmon.sim.generate import Dataset, generate

_RESET_TABLES = (
    "link_samples",
    "uplink_flows",
    "forecasts",
    "alerts",
    "labels",
    "runs",
)


def reset_run(conn: Any, run_id: str) -> None:
    """Delete all rows belonging to ``run_id`` from every run-scoped table."""
    with conn.cursor() as cur:
        for table in _RESET_TABLES:
            cur.execute(f"DELETE FROM {table} WHERE run_id = %s", (run_id,))
    conn.commit()


def load_history(conn: Any, ds: Dataset) -> None:
    """Upsert link/run metadata and insert pre-test history samples in one transaction."""
    history_rows = [
        (s.time, ds.run_id, ds.link_id, s.bps, s.util)
        for s in ds.samples
        if s.time < ds.test_start
    ]
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO links (link_id, name, capacity_bps, source, interval_s)
            VALUES (%s, %s, %s, 'synthetic', %s)
            ON CONFLICT (link_id) DO UPDATE SET
              name = EXCLUDED.name,
              capacity_bps = EXCLUDED.capacity_bps,
              source = EXCLUDED.source,
              interval_s = EXCLUDED.interval_s
            """,
            (ds.link_id, "Simulated Uplink", ds.capacity_bps, ds.interval_s),
        )
        cur.execute(
            """
            INSERT INTO runs (run_id, source, seed, replay_start)
            VALUES (%s, 'synthetic', %s, %s)
            ON CONFLICT (run_id) DO UPDATE SET
              source = EXCLUDED.source,
              seed = EXCLUDED.seed,
              replay_start = EXCLUDED.replay_start,
              started_at = now()
            """,
            (ds.run_id, ds.seed, ds.test_start),
        )
        if history_rows:
            cur.executemany(
                """
                INSERT INTO link_samples (time, run_id, link_id, bps, util)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (run_id, link_id, time) DO UPDATE SET
                  bps = EXCLUDED.bps,
                  util = EXCLUDED.util
                """,
                history_rows,
            )
    conn.commit()


def stream(
    conn: Any,
    ds: Dataset,
    speed: float,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    stop_event: threading.Event | None = None,
) -> None:
    """Stream test-period samples, flows, and labels on an absolute wall-clock schedule."""
    if speed <= 0:
        raise ValueError(f"speed must be positive, got {speed}")

    test_samples = [s for s in ds.samples if s.time >= ds.test_start]
    if not test_samples:
        return

    flows_by_time: dict[Any, list[dict]] = defaultdict(list)
    for fl in ds.flows:
        if fl["time"] >= ds.test_start:
            flows_by_time[fl["time"]].append(fl)

    labels = sorted(ds.labels, key=lambda lbl: (lbl.start_time, lbl.kind))
    label_idx = 0

    t0_wall = clock()
    t0_data = ds.test_start

    for s in test_samples:
        if stop_event is not None and stop_event.is_set():
            return

        target_wall = t0_wall + (s.time - t0_data).total_seconds() / speed
        delay = target_wall - clock()
        if delay > 0.0:
            if stop_event is not None and sleep is time.sleep:
                if stop_event.wait(delay):
                    return
            else:
                sleep(delay)
                if stop_event is not None and stop_event.is_set():
                    return

        sample_flows = flows_by_time.get(s.time, ())
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO link_samples (time, run_id, link_id, bps, util)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (run_id, link_id, time) DO UPDATE SET
                  bps = EXCLUDED.bps,
                  util = EXCLUDED.util
                """,
                (s.time, ds.run_id, ds.link_id, s.bps, s.util),
            )
            if sample_flows:
                cur.executemany(
                    """
                    INSERT INTO uplink_flows (
                      time, octets, packets, src_host, dst_host, proto, dst_port, run_id
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    [
                        (
                            fl["time"],
                            fl["octets"],
                            fl["packets"],
                            fl["src_host"],
                            fl["dst_host"],
                            fl["proto"],
                            fl["dst_port"],
                            ds.run_id,
                        )
                        for fl in sample_flows
                    ],
                )
            while label_idx < len(labels) and labels[label_idx].start_time <= s.time:
                lbl = labels[label_idx]
                cur.execute(
                    """
                    INSERT INTO labels (run_id, link_id, kind, start_time, end_time)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (run_id, link_id, kind, start_time) DO UPDATE SET
                      end_time = EXCLUDED.end_time
                    """,
                    (ds.run_id, ds.link_id, lbl.kind, lbl.start_time, lbl.end_time),
                )
                label_idx += 1
        conn.commit()


def run_replay(
    scenario: str,
    seed: int,
    speed: float,
    stop_event: threading.Event,
) -> None:
    """Reset the run, load history, and stream test samples/flows/labels until done or stopped."""
    ds = generate(scenario=scenario, seed=seed)
    if stop_event.is_set():
        return
    with connect() as conn:
        reset_run(conn, ds.run_id)
        if stop_event.is_set():
            return
        load_history(conn, ds)
        if stop_event.is_set():
            return
        stream(conn, ds, speed=speed, stop_event=stop_event)
