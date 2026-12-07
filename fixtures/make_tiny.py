#!/usr/bin/env python3
"""Generate fixtures/tiny/ using only the Python standard library."""

from __future__ import annotations

import csv
import json
import math
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent / "tiny"
EPOCH_HISTORY = datetime(2026, 1, 1, tzinfo=timezone.utc)
INTERVAL_S = 60
HISTORY_DAYS = 2
TEST_DAYS = 1
TOTAL_SAMPLES = (HISTORY_DAYS + TEST_DAYS) * 1440
CAPACITY_BPS = 100_000_000.0
TEST_START = EPOCH_HISTORY + timedelta(days=HISTORY_DAYS)

BG_HOSTS = [
    ("192.0.2.10", "198.51.100.10", 6, 443, 0.40),
    ("192.0.2.11", "198.51.100.20", 6, 443, 0.25),
    ("192.0.2.12", "198.51.100.30", 17, 53, 0.20),
    ("192.0.2.13", "198.51.100.40", 6, 80, 0.15),
]
INJ_HOST = ("192.0.2.200", "198.51.100.200", 6, 873)


def iso_z(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def sat_intervals(utils: list[float], threshold: float = 0.95, min_len: int = 3, merge_gap: int = 10) -> list[tuple[int, int]]:
    runs: list[tuple[int, int]] = []
    start: int | None = None
    for i, u in enumerate(utils):
        if u >= threshold:
            if start is None:
                start = i
        elif start is not None:
            if i - start >= min_len:
                runs.append((start, i))
            start = None
    if start is not None and len(utils) - start >= min_len:
        runs.append((start, len(utils)))
    if not runs:
        return []
    merged = [runs[0]]
    for s, e in runs[1:]:
        ps, pe = merged[-1]
        if s - pe < merge_gap:
            merged[-1] = (ps, e)
        else:
            merged.append((s, e))
    return merged


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    rng = random.Random(42)

    ramp_start = HISTORY_DAYS * 1440 + 14 * 60      # day 3, 14:00
    ramp_peak = ramp_start + 60                      # day 3, 15:00
    ramp_end = ramp_peak + 20                        # day 3, 15:20

    times: list[datetime] = []
    utils: list[float] = []
    injected_utils: list[float] = []

    for i in range(TOTAL_SAMPLES):
        t = EPOCH_HISTORY + timedelta(seconds=i * INTERVAL_S)
        times.append(t)
        minute_of_day = i % 1440
        base = 0.325 - 0.225 * math.cos(2.0 * math.pi * (minute_of_day - 180) / 1440.0)
        noise = rng.gauss(0.0, 0.005)
        bg = max(0.02, min(0.90, base + noise))

        inj = 0.0
        if ramp_start <= i < ramp_peak:
            frac = (i - ramp_start + 1) / 60.0
            target = 1.0
            inj = max(0.0, (target - bg) * frac)
        elif ramp_peak <= i < ramp_end:
            inj = max(0.0, 1.0 - bg)

        total = max(0.0, min(1.0, bg + inj))
        utils.append(round(total, 6))
        injected_utils.append(inj)

    meta = {
        "run_id": "tiny-0",
        "seed": 0,
        "scenario": "tiny",
        "link_id": "uplink-sim",
        "interval_s": INTERVAL_S,
        "capacity_bps": CAPACITY_BPS,
        "test_start": iso_z(TEST_START),
        "synthetic": True,
    }
    (OUT_DIR / "meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")

    with (OUT_DIR / "samples.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["time", "util", "bps"])
        for t, u in zip(times, utils):
            bps = round(u * CAPACITY_BPS, 2)
            w.writerow([iso_z(t), f"{u:.6f}", f"{bps:.2f}"])

    with (OUT_DIR / "labels.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["kind", "start_time", "end_time"])
        w.writerow(["ramp", iso_z(times[ramp_start]), iso_z(times[ramp_end])])
        for s, e in sat_intervals(utils):
            w.writerow(["saturation", iso_z(times[s]), iso_z(times[e])])

    with (OUT_DIR / "flows.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["time", "octets", "packets", "src_host", "dst_host", "proto", "dst_port"])
        for t, u, inj in zip(times, utils, injected_utils):
            total_octets = int(round(u * CAPACITY_BPS * INTERVAL_S / 8.0))
            inj_octets = int(round((inj / u) * total_octets)) if u > 0 and inj > 0 else 0
            bg_octets = total_octets - inj_octets
            remaining = bg_octets
            for idx, (src, dst, proto, port, share) in enumerate(BG_HOSTS):
                if idx == len(BG_HOSTS) - 1:
                    octs = remaining
                else:
                    octs = int(round(bg_octets * share))
                    remaining -= octs
                pkts = max(1, octs // 1000)
                w.writerow([iso_z(t), octs, pkts, src, dst, proto, port])
            if inj_octets > 0:
                pkts = max(1, inj_octets // 1200)
                w.writerow([iso_z(t), inj_octets, pkts, *INJ_HOST])


if __name__ == "__main__":
    main()
