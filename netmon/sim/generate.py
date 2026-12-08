"""Deterministic synthetic dataset generator and CSV/JSON writer."""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np

from netmon.contracts import EPOCH_HISTORY, EPOCH_TEST, saturation_intervals
from netmon.sim.events import Event, apply_event, schedule_demo, schedule_eval
from netmon.sim.flows import make_flows
from netmon.sim.profile import base_demand

HISTORY_DAYS = 14
INTERVAL_S = 60
CAPACITY_BPS = 100_000_000.0
LINK_ID = "uplink-sim"
MINUTES_PER_DAY = 1440


def _iso_z(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class SampleRow:
    time: datetime
    util: float
    bps: float


@dataclass(frozen=True)
class LabelRow:
    kind: str
    start_time: datetime
    end_time: datetime


@dataclass(frozen=True)
class Dataset:
    run_id: str
    seed: int
    scenario: str
    link_id: str
    interval_s: int
    capacity_bps: float
    test_start: datetime
    synthetic: bool
    samples: list[SampleRow]
    labels: list[LabelRow]
    flows: list[dict]

    def to_meta(self) -> dict:
        return {
            "run_id": self.run_id,
            "seed": self.seed,
            "scenario": self.scenario,
            "link_id": self.link_id,
            "interval_s": self.interval_s,
            "capacity_bps": self.capacity_bps,
            "test_start": _iso_z(self.test_start),
            "synthetic": self.synthetic,
        }


def generate(scenario: str, seed: int, noise_scale: float = 1.0) -> Dataset:
    """Generate a deterministic 14-day-history + test-period synthetic dataset."""
    if scenario not in ("demo", "eval"):
        raise ValueError(f"Unknown scenario {scenario!r}; expected 'demo' or 'eval'")

    test_days = 1 if scenario == "demo" else 7
    history_len = HISTORY_DAYS * MINUTES_PER_DAY
    test_len = test_days * MINUTES_PER_DAY
    total_len = history_len + test_len

    rng = np.random.default_rng(seed)
    times = [EPOCH_HISTORY + timedelta(seconds=i * INTERVAL_S) for i in range(total_len)]
    base = base_demand(times, rng, noise_scale=noise_scale)

    events: list[Event] = schedule_demo() if scenario == "demo" else schedule_eval(rng, test_days)
    test_demand = base[history_len:].copy()
    for ev in events:
        test_demand = apply_event(test_demand, ev, rng)

    full_demand = base.copy()
    full_demand[history_len:] = test_demand

    cap = np.clip(0.985 + rng.uniform(-0.005, 0.015, size=total_len), 0.96, 1.0)
    raw_util = np.clip(np.minimum(full_demand, cap), 0.0, 1.0)
    utils = [round(float(u), 6) for u in raw_util]

    samples = [
        SampleRow(time=t, util=u, bps=round(u * CAPACITY_BPS, 2))
        for t, u in zip(times, utils)
    ]

    injected = np.maximum(0.0, full_demand - base)
    flows = make_flows(times, utils, injected, CAPACITY_BPS, rng)

    labels: list[LabelRow] = []
    for ev in events:
        start_t = EPOCH_TEST + timedelta(seconds=ev.start * INTERVAL_S)
        end_t = EPOCH_TEST + timedelta(seconds=(ev.start + ev.duration) * INTERVAL_S)
        labels.append(LabelRow(kind=ev.kind, start_time=start_t, end_time=end_t))

    for s_idx, e_idx in saturation_intervals(utils):
        start_t = EPOCH_HISTORY + timedelta(seconds=s_idx * INTERVAL_S)
        end_t = EPOCH_HISTORY + timedelta(seconds=e_idx * INTERVAL_S)
        labels.append(LabelRow(kind="saturation", start_time=start_t, end_time=end_t))

    labels.sort(key=lambda row: (row.start_time, row.kind))

    return Dataset(
        run_id=f"{scenario}-{seed}",
        seed=int(seed),
        scenario=scenario,
        link_id=LINK_ID,
        interval_s=INTERVAL_S,
        capacity_bps=CAPACITY_BPS,
        test_start=EPOCH_TEST,
        synthetic=True,
        samples=samples,
        labels=labels,
        flows=flows,
    )


def write(dataset: Dataset, out_dir: str | Path) -> Path:
    """Write ``dataset`` to ``out_dir`` (meta.json, samples.csv, labels.csv, flows.csv)."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    (out / "meta.json").write_text(
        json.dumps(dataset.to_meta(), indent=2) + "\n",
        encoding="utf-8",
    )

    with (out / "samples.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["time", "util", "bps"])
        for s in dataset.samples:
            w.writerow([_iso_z(s.time), f"{s.util:.6f}", f"{s.bps:.2f}"])

    with (out / "labels.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["kind", "start_time", "end_time"])
        for lbl in dataset.labels:
            w.writerow([lbl.kind, _iso_z(lbl.start_time), _iso_z(lbl.end_time)])

    with (out / "flows.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["time", "octets", "packets", "src_host", "dst_host", "proto", "dst_port"])
        for fl in dataset.flows:
            w.writerow(
                [
                    _iso_z(fl["time"]),
                    fl["octets"],
                    fl["packets"],
                    fl["src_host"],
                    fl["dst_host"],
                    fl["proto"],
                    fl["dst_port"],
                ]
            )

    return out
