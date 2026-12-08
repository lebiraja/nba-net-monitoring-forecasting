"""Seed TimescaleDB (or build an in-memory fixture bundle) from fixtures/tiny/."""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import netmon.db as db_mod

FIXTURE_DIR = Path(__file__).resolve().parents[2] / "fixtures" / "tiny"


def _parse_iso(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


@dataclass
class FixtureBundle:
    links: list[dict[str, Any]]
    runs: list[dict[str, Any]]
    samples: list[dict[str, Any]]
    flows: list[dict[str, Any]]
    forecasts: list[dict[str, Any]]
    alerts: list[dict[str, Any]]
    labels: list[dict[str, Any]]
    eval_results: list[dict[str, Any]]


def build_fixture_bundle(now: datetime | None = None) -> FixtureBundle:
    """Build deterministic fixture records from fixtures/tiny/ plus synthetic live/eval rows."""
    meta = json.loads((FIXTURE_DIR / "meta.json").read_text(encoding="utf-8"))
    test_start = _parse_iso(meta["test_start"])
    mid_cutoff = _parse_iso("2026-01-03T14:38:00Z")
    ref_now = (now or datetime.now(UTC)).astimezone(UTC).replace(microsecond=0)
    ref_now = ref_now - timedelta(seconds=ref_now.second % 15)

    with (FIXTURE_DIR / "samples.csv").open(encoding="utf-8") as f:
        tiny_samples = [
            {
                "time": _parse_iso(r["time"]),
                "util": float(r["util"]),
                "bps": float(r["bps"]),
            }
            for r in csv.DictReader(f)
        ]

    with (FIXTURE_DIR / "flows.csv").open(encoding="utf-8") as f:
        tiny_flows = [
            {
                "time": _parse_iso(r["time"]),
                "octets": int(r["octets"]),
                "packets": int(r["packets"]),
                "src_host": r["src_host"],
                "dst_host": r["dst_host"],
                "proto": int(r["proto"]),
                "dst_port": int(r["dst_port"]),
            }
            for r in csv.DictReader(f)
        ]

    with (FIXTURE_DIR / "labels.csv").open(encoding="utf-8") as f:
        tiny_labels = [
            {
                "kind": r["kind"],
                "start_time": _parse_iso(r["start_time"]),
                "end_time": _parse_iso(r["end_time"]),
            }
            for r in csv.DictReader(f)
        ]

    links = [
        {
            "link_id": "uplink-sim",
            "name": "Simulated campus uplink",
            "capacity_bps": float(meta["capacity_bps"]),
            "source": "synthetic",
            "interval_s": int(meta["interval_s"]),
        },
        {
            "link_id": "uplink-live",
            "name": "Virtual node eth0",
            "capacity_bps": 10_000_000.0,
            "source": "live",
            "interval_s": 15,
        },
    ]

    # Order newest first when sorted by started_at DESC: demo-7, live, tiny-0
    runs = [
        {
            "run_id": "demo-7",
            "source": "synthetic",
            "seed": 7,
            "replay_start": test_start,
            "started_at": ref_now - timedelta(seconds=10),
        },
        {
            "run_id": "live",
            "source": "live",
            "seed": None,
            "replay_start": None,
            "started_at": ref_now - timedelta(minutes=15),
        },
        {
            "run_id": "tiny-0",
            "source": "synthetic",
            "seed": 0,
            "replay_start": test_start,
            "started_at": ref_now - timedelta(hours=1),
        },
    ]

    samples: list[dict[str, Any]] = []
    for s in tiny_samples:
        samples.append({"run_id": "tiny-0", "link_id": "uplink-sim", **s})
        if s["time"] <= mid_cutoff:
            samples.append({"run_id": "demo-7", "link_id": "uplink-sim", **s})

    flows: list[dict[str, Any]] = []
    for fl in tiny_flows:
        flows.append({"run_id": "tiny-0", **fl})
        if fl["time"] <= mid_cutoff:
            flows.append({"run_id": "demo-7", **fl})

    # Live virtual node ramp (last 40 minutes at 15 s intervals = 160 samples)
    live_cap = 10_000_000.0
    live_count = 160
    live_samples: list[dict[str, Any]] = []
    for idx in range(live_count):
        t = ref_now - timedelta(seconds=(live_count - 1 - idx) * 15)
        if idx < 100:
            u = 0.14 + 0.015 * ((idx % 7) - 3) / 3.0
        else:
            progress = (idx - 100) / 59.0
            u = 0.15 + 0.64 * progress + 0.008 * ((idx % 5) - 2) / 2.0
        u = round(max(0.05, min(0.98, u)), 6)
        bps = round(u * live_cap, 2)
        sample = {"run_id": "live", "link_id": "uplink-live", "time": t, "util": u, "bps": bps}
        samples.append(sample)
        live_samples.append(sample)
        if idx >= live_count - 60:
            total_oct = int(round(bps * 15.0 / 8.0))
            iperf_oct = int(round(total_oct * (0.78 if idx >= 100 else 0.25)))
            bg_oct = max(0, total_oct - iperf_oct)
            flows.append(
                {
                    "run_id": "live",
                    "time": t,
                    "octets": iperf_oct,
                    "packets": max(1, iperf_oct // 1400),
                    "src_host": "10.89.0.12",
                    "dst_host": "10.89.0.10",
                    "proto": 17,
                    "dst_port": 5201,
                }
            )
            flows.append(
                {
                    "run_id": "live",
                    "time": t,
                    "octets": bg_oct,
                    "packets": max(1, bg_oct // 900),
                    "src_host": "10.89.0.14",
                    "dst_host": "10.89.0.10",
                    "proto": 6,
                    "dst_port": 443,
                }
            )

    forecasts = [
        # Mid-ramp active forecast for demo-7 (made_at 14:38, crossing 95% near 14:53)
        {
            "made_at": mid_cutoff,
            "run_id": "demo-7",
            "link_id": "uplink-sim",
            "method": "forecast",
            "horizon": 15,
            "target_time": mid_cutoff + timedelta(minutes=15),
            "util_pred": 0.954,
            "util_low": 0.912,
            "util_high": 0.996,
        },
        {
            "made_at": mid_cutoff,
            "run_id": "demo-7",
            "link_id": "uplink-sim",
            "method": "forecast",
            "horizon": 30,
            "target_time": mid_cutoff + timedelta(minutes=30),
            "util_pred": 0.992,
            "util_low": 0.920,
            "util_high": 1.0,
        },
        {
            "made_at": mid_cutoff,
            "run_id": "demo-7",
            "link_id": "uplink-sim",
            "method": "forecast",
            "horizon": 60,
            "target_time": mid_cutoff + timedelta(minutes=60),
            "util_pred": 0.996,
            "util_low": 0.895,
            "util_high": 1.0,
        },
        {
            "made_at": mid_cutoff,
            "run_id": "demo-7",
            "link_id": "uplink-sim",
            "method": "linear",
            "horizon": 15,
            "target_time": mid_cutoff + timedelta(minutes=15),
            "util_pred": 0.964,
            "util_low": None,
            "util_high": None,
        },
        {
            "made_at": mid_cutoff,
            "run_id": "demo-7",
            "link_id": "uplink-sim",
            "method": "linear",
            "horizon": 30,
            "target_time": mid_cutoff + timedelta(minutes=30),
            "util_pred": 1.0,
            "util_low": None,
            "util_high": None,
        },
        {
            "made_at": mid_cutoff,
            "run_id": "demo-7",
            "link_id": "uplink-sim",
            "method": "linear",
            "horizon": 60,
            "target_time": mid_cutoff + timedelta(minutes=60),
            "util_pred": 1.0,
            "util_low": None,
            "util_high": None,
        },
        # Completed tiny-0 latest forecast at end of day
        {
            "made_at": _parse_iso("2026-01-03T23:59:00Z"),
            "run_id": "tiny-0",
            "link_id": "uplink-sim",
            "method": "forecast",
            "horizon": 15,
            "target_time": _parse_iso("2026-01-04T00:14:00Z"),
            "util_pred": 0.161,
            "util_low": 0.135,
            "util_high": 0.187,
        },
        {
            "made_at": _parse_iso("2026-01-03T23:59:00Z"),
            "run_id": "tiny-0",
            "link_id": "uplink-sim",
            "method": "forecast",
            "horizon": 30,
            "target_time": _parse_iso("2026-01-04T00:29:00Z"),
            "util_pred": 0.151,
            "util_low": 0.105,
            "util_high": 0.197,
        },
        {
            "made_at": _parse_iso("2026-01-03T23:59:00Z"),
            "run_id": "tiny-0",
            "link_id": "uplink-sim",
            "method": "forecast",
            "horizon": 60,
            "target_time": _parse_iso("2026-01-04T00:59:00Z"),
            "util_pred": 0.134,
            "util_low": 0.062,
            "util_high": 0.206,
        },
        # Live ramp forecast (horizons 4, 8, 16 at 15 s = +1m, +2m, +4m)
        {
            "made_at": ref_now,
            "run_id": "live",
            "link_id": "uplink-live",
            "method": "forecast",
            "horizon": 4,
            "target_time": ref_now + timedelta(minutes=1),
            "util_pred": 0.855,
            "util_low": 0.830,
            "util_high": 0.880,
        },
        {
            "made_at": ref_now,
            "run_id": "live",
            "link_id": "uplink-live",
            "method": "forecast",
            "horizon": 8,
            "target_time": ref_now + timedelta(minutes=2),
            "util_pred": 0.918,
            "util_low": 0.870,
            "util_high": 0.966,
        },
        {
            "made_at": ref_now,
            "run_id": "live",
            "link_id": "uplink-live",
            "method": "forecast",
            "horizon": 16,
            "target_time": ref_now + timedelta(minutes=4),
            "util_pred": 0.992,
            "util_low": 0.910,
            "util_high": 1.0,
        },
    ]

    alerts = [
        # demo-7 active warnings before saturation onset (14:53)
        {
            "run_id": "demo-7",
            "link_id": "uplink-sim",
            "method": "robust_z",
            "kind": "anomaly_high",
            "raised_at": _parse_iso("2026-01-03T14:20:00Z"),
            "cleared_at": None,
            "eta": None,
            "value": 0.709716,
            "detail": {"z": 6.4},
        },
        {
            "run_id": "demo-7",
            "link_id": "uplink-sim",
            "method": "forecast",
            "kind": "saturation_warning",
            "raised_at": _parse_iso("2026-01-03T14:25:00Z"),
            "cleared_at": None,
            "eta": _parse_iso("2026-01-03T14:53:00Z"),
            "value": 0.744125,
            "detail": {"horizon_min": 28},
        },
        {
            "run_id": "demo-7",
            "link_id": "uplink-sim",
            "method": "linear",
            "kind": "saturation_warning",
            "raised_at": _parse_iso("2026-01-03T14:28:00Z"),
            "cleared_at": None,
            "eta": _parse_iso("2026-01-03T14:51:00Z"),
            "value": 0.770782,
            "detail": {},
        },
        {
            "run_id": "demo-7",
            "link_id": "uplink-sim",
            "method": "thr80_1",
            "kind": "threshold",
            "raised_at": _parse_iso("2026-01-03T14:33:00Z"),
            "cleared_at": None,
            "eta": None,
            "value": 0.803072,
            "detail": {"threshold": 0.8},
        },
        {
            "run_id": "demo-7",
            "link_id": "uplink-sim",
            "method": "thr80_5",
            "kind": "threshold",
            "raised_at": _parse_iso("2026-01-03T14:37:00Z"),
            "cleared_at": None,
            "eta": None,
            "value": 0.834905,
            "detail": {"threshold": 0.8},
        },
        # tiny-0 completed run with all 7 methods
        {
            "run_id": "tiny-0",
            "link_id": "uplink-sim",
            "method": "robust_z",
            "kind": "anomaly_high",
            "raised_at": _parse_iso("2026-01-03T14:20:00Z"),
            "cleared_at": _parse_iso("2026-01-03T15:24:00Z"),
            "eta": None,
            "value": 0.709716,
            "detail": {"z": 6.4},
        },
        {
            "run_id": "tiny-0",
            "link_id": "uplink-sim",
            "method": "forecast",
            "kind": "saturation_warning",
            "raised_at": _parse_iso("2026-01-03T14:25:00Z"),
            "cleared_at": _parse_iso("2026-01-03T15:30:00Z"),
            "eta": _parse_iso("2026-01-03T14:53:00Z"),
            "value": 0.744125,
            "detail": {"lead_min": 28},
        },
        {
            "run_id": "tiny-0",
            "link_id": "uplink-sim",
            "method": "linear",
            "kind": "saturation_warning",
            "raised_at": _parse_iso("2026-01-03T14:28:00Z"),
            "cleared_at": _parse_iso("2026-01-03T15:28:00Z"),
            "eta": _parse_iso("2026-01-03T14:51:00Z"),
            "value": 0.770782,
            "detail": {},
        },
        {
            "run_id": "tiny-0",
            "link_id": "uplink-sim",
            "method": "thr80_1",
            "kind": "threshold",
            "raised_at": _parse_iso("2026-01-03T14:33:00Z"),
            "cleared_at": _parse_iso("2026-01-03T15:18:00Z"),
            "eta": None,
            "value": 0.803072,
            "detail": {"threshold": 0.8},
        },
        {
            "run_id": "tiny-0",
            "link_id": "uplink-sim",
            "method": "thr80_5",
            "kind": "threshold",
            "raised_at": _parse_iso("2026-01-03T14:37:00Z"),
            "cleared_at": _parse_iso("2026-01-03T15:18:00Z"),
            "eta": None,
            "value": 0.834905,
            "detail": {"threshold": 0.8},
        },
        {
            "run_id": "tiny-0",
            "link_id": "uplink-sim",
            "method": "thr90_1",
            "kind": "threshold",
            "raised_at": _parse_iso("2026-01-03T14:46:00Z"),
            "cleared_at": _parse_iso("2026-01-03T15:17:00Z"),
            "eta": None,
            "value": 0.904020,
            "detail": {"threshold": 0.9},
        },
        {
            "run_id": "tiny-0",
            "link_id": "uplink-sim",
            "method": "thr90_5",
            "kind": "threshold",
            "raised_at": _parse_iso("2026-01-03T14:50:00Z"),
            "cleared_at": _parse_iso("2026-01-03T15:17:00Z"),
            "eta": None,
            "value": 0.931541,
            "detail": {"threshold": 0.9},
        },
        # Live warning (exact sample value at idx 150)
        {
            "run_id": "live",
            "link_id": "uplink-live",
            "method": "forecast",
            "kind": "saturation_warning",
            "raised_at": live_samples[150]["time"],
            "cleared_at": None,
            "eta": ref_now + timedelta(minutes=3),
            "value": live_samples[150]["util"],
            "detail": {"source": "live"},
        },
    ]

    labels: list[dict[str, Any]] = []
    for lbl in tiny_labels:
        labels.append({"run_id": "tiny-0", "link_id": "uplink-sim", **lbl})
        if lbl["kind"] == "ramp":
            labels.append({"run_id": "demo-7", "link_id": "uplink-sim", **lbl})

    eval_rows = [
        # Saturation warnings (matching evaluate.py metric & scope names)
        ("forecast", "median_lead_min", "ramp", 26.0),
        ("forecast", "p25_lead_min", "ramp", 19.0),
        ("forecast", "events_total", "ramp", 40.0),
        ("forecast", "events_detected", "ramp", 40.0),
        ("forecast", "events_warned_before_onset", "ramp", 38.0),
        ("forecast", "false_episodes_per_day", "all", 0.14),
        ("forecast", "false_alarm_min_per_day", "all", 1.8),
        ("forecast", "precision", "all", 0.92),

        ("linear", "median_lead_min", "ramp", 21.0),
        ("linear", "p25_lead_min", "ramp", 12.0),
        ("linear", "events_total", "ramp", 40.0),
        ("linear", "events_detected", "ramp", 40.0),
        ("linear", "events_warned_before_onset", "ramp", 35.0),
        ("linear", "false_episodes_per_day", "all", 0.43),
        ("linear", "false_alarm_min_per_day", "all", 5.2),
        ("linear", "precision", "all", 0.78),

        ("thr80_1", "median_lead_min", "ramp", 19.0),
        ("thr80_1", "p25_lead_min", "ramp", 14.0),
        ("thr80_1", "events_total", "ramp", 40.0),
        ("thr80_1", "events_detected", "ramp", 40.0),
        ("thr80_1", "events_warned_before_onset", "ramp", 38.0),
        ("thr80_1", "false_episodes_per_day", "all", 2.57),
        ("thr80_1", "false_alarm_min_per_day", "all", 8.4),
        ("thr80_1", "precision", "all", 0.31),

        ("thr80_5", "median_lead_min", "ramp", 15.0),
        ("thr80_5", "p25_lead_min", "ramp", 11.0),
        ("thr80_5", "events_total", "ramp", 40.0),
        ("thr80_5", "events_detected", "ramp", 40.0),
        ("thr80_5", "events_warned_before_onset", "ramp", 37.0),
        ("thr80_5", "false_episodes_per_day", "all", 0.86),
        ("thr80_5", "false_alarm_min_per_day", "all", 6.1),
        ("thr80_5", "precision", "all", 0.61),

        ("thr90_1", "median_lead_min", "ramp", 9.0),
        ("thr90_1", "p25_lead_min", "ramp", 6.0),
        ("thr90_1", "events_total", "ramp", 40.0),
        ("thr90_1", "events_detected", "ramp", 40.0),
        ("thr90_1", "events_warned_before_onset", "ramp", 34.0),
        ("thr90_1", "false_episodes_per_day", "all", 0.71),
        ("thr90_1", "false_alarm_min_per_day", "all", 2.1),
        ("thr90_1", "precision", "all", 0.68),

        ("thr90_5", "median_lead_min", "ramp", 4.0),
        ("thr90_5", "p25_lead_min", "ramp", 2.0),
        ("thr90_5", "events_total", "ramp", 40.0),
        ("thr90_5", "events_detected", "ramp", 40.0),
        ("thr90_5", "events_warned_before_onset", "ramp", 30.0),
        ("thr90_5", "false_episodes_per_day", "all", 0.14),
        ("thr90_5", "false_alarm_min_per_day", "all", 0.9),
        ("thr90_5", "precision", "all", 0.91),

        # Step events
        ("forecast", "median_lead_min", "step", 0.0),
        ("forecast", "p25_lead_min", "step", 0.0),
        ("forecast", "events_total", "step", 20.0),
        ("forecast", "events_detected", "step", 20.0),
        ("forecast", "events_warned_before_onset", "step", 0.0),
        ("linear", "median_lead_min", "step", 0.0),
        ("linear", "p25_lead_min", "step", 0.0),
        ("linear", "events_total", "step", 20.0),
        ("linear", "events_detected", "step", 20.0),
        ("linear", "events_warned_before_onset", "step", 0.0),
        ("thr80_1", "median_lead_min", "step", 1.0),
        ("thr80_1", "p25_lead_min", "step", 0.0),
        ("thr80_1", "events_total", "step", 20.0),
        ("thr80_1", "events_detected", "step", 20.0),
        ("thr80_1", "events_warned_before_onset", "step", 7.0),
        ("thr80_5", "median_lead_min", "step", 0.0),
        ("thr80_5", "p25_lead_min", "step", 0.0),
        ("thr80_5", "events_total", "step", 20.0),
        ("thr80_5", "events_detected", "step", 20.0),
        ("thr80_5", "events_warned_before_onset", "step", 0.0),
        ("thr90_1", "median_lead_min", "step", 0.0),
        ("thr90_1", "p25_lead_min", "step", 0.0),
        ("thr90_1", "events_total", "step", 20.0),
        ("thr90_1", "events_detected", "step", 20.0),
        ("thr90_1", "events_warned_before_onset", "step", 3.0),
        ("thr90_5", "median_lead_min", "step", 0.0),
        ("thr90_5", "p25_lead_min", "step", 0.0),
        ("thr90_5", "events_total", "step", 20.0),
        ("thr90_5", "events_detected", "step", 20.0),
        ("thr90_5", "events_warned_before_onset", "step", 0.0),

        # Forecast MAE (percentage points)
        ("forecast", "mae_pp", "h15", 2.8),
        ("forecast", "mae_pp", "h30", 4.1),
        ("forecast", "mae_pp", "h60", 6.4),
        ("linear", "mae_pp", "h15", 4.2),
        ("linear", "mae_pp", "h30", 7.8),
        ("linear", "mae_pp", "h60", 15.6),
        ("persistence", "mae_pp", "h15", 5.1),
        ("persistence", "mae_pp", "h30", 8.9),
        ("persistence", "mae_pp", "h60", 14.3),
        ("profile", "mae_pp", "h15", 6.3),
        ("profile", "mae_pp", "h30", 6.3),
        ("profile", "mae_pp", "h60", 6.3),

        ("forecast", "mae_pp", "ramp_h15", 4.6),
        ("forecast", "mae_pp", "ramp_h30", 7.9),
        ("forecast", "mae_pp", "ramp_h60", 13.2),
        ("linear", "mae_pp", "ramp_h15", 5.4),
        ("linear", "mae_pp", "ramp_h30", 9.6),
        ("linear", "mae_pp", "ramp_h60", 18.4),
        ("persistence", "mae_pp", "ramp_h15", 11.2),
        ("persistence", "mae_pp", "ramp_h30", 20.4),
        ("persistence", "mae_pp", "ramp_h60", 33.8),
        ("profile", "mae_pp", "ramp_h15", 28.5),
        ("profile", "mae_pp", "ramp_h30", 31.0),
        ("profile", "mae_pp", "ramp_h60", 34.2),

        # Anomaly detection
        ("robust_z", "anomaly_detection_rate", "all", 0.91),
        ("robust_z", "anomaly_median_delay_min", "all", 4.0),
        ("robust_z", "anomaly_false_episodes_per_day", "all", 0.29),
        ("robust_z", "anomaly_detection_rate", "offhours", 1.0),
        ("robust_z", "anomaly_detection_rate", "drop", 0.95),
        ("thr80_1", "anomaly_detection_rate", "all", 0.52),
        ("thr80_1", "anomaly_median_delay_min", "all", 18.0),
        ("thr80_1", "anomaly_false_episodes_per_day", "all", 2.57),
        ("thr80_1", "anomaly_detection_rate", "offhours", 0.0),
        ("thr80_1", "anomaly_detection_rate", "drop", 0.0),
        ("thr90_1", "anomaly_detection_rate", "all", 0.41),
        ("thr90_1", "anomaly_median_delay_min", "all", 26.0),
        ("thr90_1", "anomaly_false_episodes_per_day", "all", 0.71),
        ("thr90_1", "anomaly_detection_rate", "offhours", 0.0),
        ("thr90_1", "anomaly_detection_rate", "drop", 0.0),
    ]

    eval_results = [
        {"method": m, "metric": metric, "scope": scope, "value": val}
        for m, metric, scope, val in eval_rows
    ]

    return FixtureBundle(
        links=links,
        runs=runs,
        samples=samples,
        flows=flows,
        forecasts=forecasts,
        alerts=alerts,
        labels=labels,
        eval_results=eval_results,
    )


def seed_database(conn: Any, bundle: FixtureBundle | None = None) -> FixtureBundle:
    """Idempotently load the fixture bundle into TimescaleDB."""
    data = bundle or build_fixture_bundle()
    run_ids = [r["run_id"] for r in data.runs]

    with conn.cursor() as cur:
        for link in data.links:
            cur.execute(
                """
                INSERT INTO links (link_id, name, capacity_bps, source, interval_s)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (link_id) DO UPDATE SET
                  name = EXCLUDED.name,
                  capacity_bps = EXCLUDED.capacity_bps,
                  source = EXCLUDED.source,
                  interval_s = EXCLUDED.interval_s
                """,
                (link["link_id"], link["name"], link["capacity_bps"], link["source"], link["interval_s"]),
            )

        for rid in run_ids:
            for table in ("link_samples", "uplink_flows", "forecasts", "alerts", "labels", "runs"):
                cur.execute(f"DELETE FROM {table} WHERE run_id = %s", (rid,))

        for run in data.runs:
            cur.execute(
                """
                INSERT INTO runs (run_id, source, seed, replay_start, started_at)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (run_id) DO UPDATE SET
                  source = EXCLUDED.source,
                  seed = EXCLUDED.seed,
                  replay_start = EXCLUDED.replay_start,
                  started_at = EXCLUDED.started_at
                """,
                (run["run_id"], run["source"], run["seed"], run["replay_start"], run["started_at"]),
            )

        cur.executemany(
            """
            INSERT INTO link_samples (time, run_id, link_id, bps, util)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (run_id, link_id, time) DO UPDATE SET
              bps = EXCLUDED.bps,
              util = EXCLUDED.util
            """,
            [(s["time"], s["run_id"], s["link_id"], s["bps"], s["util"]) for s in data.samples],
        )

        cur.executemany(
            """
            INSERT INTO uplink_flows (time, octets, packets, src_host, dst_host, proto, dst_port, run_id)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            [
                (f["time"], f["octets"], f["packets"], f["src_host"], f["dst_host"], f["proto"], f["dst_port"], f["run_id"])
                for f in data.flows
            ],
        )

        cur.executemany(
            """
            INSERT INTO forecasts (made_at, run_id, link_id, method, horizon, target_time, util_pred, util_low, util_high)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (run_id, link_id, method, horizon, made_at) DO UPDATE SET
              target_time = EXCLUDED.target_time,
              util_pred = EXCLUDED.util_pred,
              util_low = EXCLUDED.util_low,
              util_high = EXCLUDED.util_high
            """,
            [
                (
                    fc["made_at"],
                    fc["run_id"],
                    fc["link_id"],
                    fc["method"],
                    fc["horizon"],
                    fc["target_time"],
                    fc["util_pred"],
                    fc.get("util_low"),
                    fc.get("util_high"),
                )
                for fc in data.forecasts
            ],
        )

        cur.executemany(
            """
            INSERT INTO alerts (run_id, link_id, method, kind, raised_at, cleared_at, eta, value, detail)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
            ON CONFLICT (run_id, link_id, method, raised_at, kind) DO UPDATE SET
              cleared_at = EXCLUDED.cleared_at,
              eta = EXCLUDED.eta,
              value = EXCLUDED.value,
              detail = EXCLUDED.detail
            """,
            [
                (
                    a["run_id"],
                    a["link_id"],
                    a["method"],
                    a["kind"],
                    a["raised_at"],
                    a["cleared_at"],
                    a["eta"],
                    a["value"],
                    json.dumps(a["detail"]),
                )
                for a in data.alerts
            ],
        )

        cur.executemany(
            """
            INSERT INTO labels (run_id, link_id, kind, start_time, end_time)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (run_id, link_id, kind, start_time) DO UPDATE SET
              end_time = EXCLUDED.end_time
            """,
            [(lb["run_id"], lb["link_id"], lb["kind"], lb["start_time"], lb["end_time"]) for lb in data.labels],
        )

        cur.executemany(
            """
            INSERT INTO eval_results (method, metric, scope, value)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (method, metric, scope) DO UPDATE SET
              value = EXCLUDED.value
            """,
            [(er["method"], er["metric"], er["scope"], er["value"]) for er in data.eval_results],
        )

    conn.commit()
    return data


def main() -> None:
    with db_mod.connect() as conn:
        bundle = seed_database(conn)
    print(
        f"Seeded runs={[r['run_id'] for r in bundle.runs]}, "
        f"samples={len(bundle.samples)}, flows={len(bundle.flows)}, "
        f"forecasts={len(bundle.forecasts)}, alerts={len(bundle.alerts)}, "
        f"eval_rows={len(bundle.eval_results)}"
    )


if __name__ == "__main__":
    main()
