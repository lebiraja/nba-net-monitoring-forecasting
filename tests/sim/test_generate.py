"""Tests for synthetic traffic generation, events, flows, and file output."""

from __future__ import annotations

import csv
import json
from datetime import timedelta
from pathlib import Path

import numpy as np

from netmon.contracts import EPOCH_HISTORY, EPOCH_TEST, saturation_intervals
from netmon.sim.events import Event, apply_event, schedule_demo, schedule_eval
from netmon.sim.flows import INJ_HOST
from netmon.sim.generate import CAPACITY_BPS, HISTORY_DAYS, INTERVAL_S, MINUTES_PER_DAY, generate, write
from netmon.sim.profile import base_demand, diurnal


def test_diurnal_shape() -> None:
    mins = np.arange(1440)
    vals = diurnal(mins)
    assert vals.shape == (1440,)
    assert 0.08 <= vals[3 * 60] <= 0.14
    assert vals[11 * 60] >= 0.50
    assert vals[16 * 60] >= 0.50
    assert abs(float(vals[0]) - float(vals[-1])) < 0.01


def test_determinism_byte_identical(tmp_path: Path) -> None:
    d1 = tmp_path / "run1"
    d2 = tmp_path / "run2"
    ds1 = generate("demo", seed=7)
    ds2 = generate("demo", seed=7)
    write(ds1, d1)
    write(ds2, d2)

    for fname in ("meta.json", "samples.csv", "labels.csv", "flows.csv"):
        assert (d1 / fname).read_bytes() == (d2 / fname).read_bytes()


def test_sample_count_no_gaps_and_util_bounds() -> None:
    ds_demo = generate("demo", seed=7)
    assert len(ds_demo.samples) == (HISTORY_DAYS + 1) * MINUTES_PER_DAY
    assert ds_demo.samples[0].time == EPOCH_HISTORY
    assert ds_demo.samples[HISTORY_DAYS * MINUTES_PER_DAY].time == EPOCH_TEST

    for prev, cur in zip(ds_demo.samples, ds_demo.samples[1:]):
        assert cur.time - prev.time == timedelta(seconds=INTERVAL_S)
    for s in ds_demo.samples:
        assert 0.0 <= s.util <= 1.0

    ds_eval = generate("eval", seed=3)
    assert len(ds_eval.samples) == (HISTORY_DAYS + 7) * MINUTES_PER_DAY


def test_history_has_no_events_or_saturation() -> None:
    ds = generate("eval", seed=11)
    for lbl in ds.labels:
        assert lbl.start_time >= EPOCH_TEST

    history_utils = [s.util for s in ds.samples if s.time < EPOCH_TEST]
    assert saturation_intervals(history_utils) == []


def test_eval_schedule_counts_and_spacing() -> None:
    rng = np.random.default_rng(123)
    events = schedule_eval(rng, days=7)
    counts: dict[str, int] = {}
    for ev in events:
        counts[ev.kind] = counts.get(ev.kind, 0) + 1
    assert counts == {
        "ramp": 4,
        "benign_ramp": 3,
        "step": 2,
        "benign_burst": 6,
        "offhours": 2,
        "drop": 2,
    }
    for a, b in zip(events, events[1:]):
        assert b.start - (a.start + a.duration) >= 90


def test_ramp_and_step_saturate_while_benign_never_saturates_across_20_seeds() -> None:
    for seed in range(20):
        ds = generate("eval", seed=seed)
        sat_labels = [lbl for lbl in ds.labels if lbl.kind == "saturation"]
        event_labels = [lbl for lbl in ds.labels if lbl.kind != "saturation"]

        # Every ramp and step overlaps at least one saturation interval.
        for ev in event_labels:
            if ev.kind in ("ramp", "step"):
                assert any(
                    not (sat.end_time <= ev.start_time or ev.end_time <= sat.start_time)
                    for sat in sat_labels
                ), f"seed {seed}: {ev} did not produce saturation"
            if ev.kind in ("benign_ramp", "benign_burst"):
                assert not any(
                    not (sat.end_time <= ev.start_time or ev.end_time <= sat.start_time)
                    for sat in sat_labels
                ), f"seed {seed}: {ev} unexpectedly produced saturation"


def test_isolated_benign_events_never_saturate_20_seeds() -> None:
    times = [EPOCH_TEST + timedelta(minutes=i) for i in range(1440)]
    for seed in range(20):
        rng = np.random.default_rng(seed)
        base = base_demand(times, rng, noise_scale=1.0)
        for ev in (
            Event("benign_ramp", 100, 60, 0.88),
            Event("benign_burst", 300, 4, 0.97),
            Event("benign_burst", 500, 3, 0.97),
            Event("benign_burst", 700, 2, 0.97),
        ):
            modified = apply_event(base, ev, rng)
            utils = np.clip(modified, 0.0, 1.0)
            assert saturation_intervals(utils) == []


def test_flows_sum_within_1_percent_and_include_injected_host() -> None:
    ds = generate("demo", seed=7)
    octets_by_time: dict = {}
    inj_present = False
    for fl in ds.flows:
        octets_by_time[fl["time"]] = octets_by_time.get(fl["time"], 0) + fl["octets"]
        if fl["src_host"] == INJ_HOST[0] and fl["dst_port"] == INJ_HOST[3]:
            inj_present = True
    assert inj_present

    for s in ds.samples:
        expected = s.bps * INTERVAL_S / 8.0
        actual = octets_by_time.get(s.time, 0)
        if expected > 0:
            assert abs(actual - expected) / expected <= 0.01


def test_write_creates_valid_dataset_files(tmp_path: Path) -> None:
    ds = generate("demo", seed=7)
    write(ds, tmp_path)

    meta = json.loads((tmp_path / "meta.json").read_text(encoding="utf-8"))
    assert meta["run_id"] == "demo-7"
    assert meta["synthetic"] is True
    assert meta["capacity_bps"] == CAPACITY_BPS

    with (tmp_path / "samples.csv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == len(ds.samples)

    for ev in schedule_demo():
        assert ev.kind in {"benign_burst", "benign_ramp", "ramp", "drop"}
