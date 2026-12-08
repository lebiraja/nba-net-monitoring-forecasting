"""Phase 0 contract, config, and fixture verification tests."""

from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path

from netmon.config import load_params
from netmon.contracts import SAT_MERGE_GAP, SAT_MIN_SAMPLES, SAT_THRESHOLD, saturation_intervals


def test_saturation_intervals_min_length() -> None:
    utils = [0.5, 0.96, 0.96, 0.5, 0.95, 0.95, 0.95, 0.2]
    # First run has length 2 (< 3) -> ignored; second has length 3 -> kept.
    assert saturation_intervals(utils) == [(4, 7)]


def test_saturation_intervals_merge_gap() -> None:
    # Two valid runs separated by 9 samples (< merge_gap=10) merge into one.
    utils_merge = [0.96] * 3 + [0.5] * 9 + [0.96] * 3
    assert saturation_intervals(utils_merge) == [(0, 15)]

    # Separated by 10 samples (>= merge_gap=10) do not merge.
    utils_separate = [0.96] * 3 + [0.5] * 10 + [0.96] * 3
    assert saturation_intervals(utils_separate) == [(0, 3), (13, 16)]


def test_saturation_intervals_trailing_and_defaults() -> None:
    assert SAT_THRESHOLD == 0.95
    assert SAT_MIN_SAMPLES == 3
    assert SAT_MERGE_GAP == 10
    assert saturation_intervals([0.1, 0.95, 0.98, 0.99]) == [(1, 4)]
    assert saturation_intervals([0.1, 0.95, 0.98]) == []


def test_load_params() -> None:
    syn = load_params("synthetic")
    assert syn.interval_s == 60
    assert syn.forecast_horizons == (15, 30, 60)

    live = load_params("live")
    assert live.interval_s == 15
    assert live.forecast_horizons == (4, 8, 16)


def test_tiny_fixtures_parse() -> None:
    base = Path("fixtures/tiny")
    meta = json.loads((base / "meta.json").read_text(encoding="utf-8"))
    assert meta["synthetic"] is True
    assert meta["interval_s"] == 60
    test_start = datetime.fromisoformat(meta["test_start"])

    with (base / "samples.csv").open(encoding="utf-8") as f:
        samples = list(csv.DictReader(f))
    assert len(samples) == 3 * 1440
    times = [datetime.fromisoformat(r["time"]) for r in samples]
    assert times[2 * 1440] == test_start
    utils = [float(r["util"]) for r in samples]
    assert all(0.0 <= u <= 1.0 for u in utils)

    with (base / "labels.csv").open(encoding="utf-8") as f:
        labels = list(csv.DictReader(f))
    kinds = {r["kind"] for r in labels}
    assert {"ramp", "saturation"}.issubset(kinds)

    with (base / "flows.csv").open(encoding="utf-8") as f:
        flows = list(csv.DictReader(f))
    assert len(flows) > len(samples)
    assert any(r["src_host"] == "192.0.2.200" and r["dst_port"] == "873" for r in flows)
