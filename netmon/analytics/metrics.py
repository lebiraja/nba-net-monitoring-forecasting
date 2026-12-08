"""Pure evaluation metrics for saturation warning, forecasting, and anomaly detection."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np

ANOMALY_KINDS: tuple[str, ...] = ("ramp", "step", "offhours", "drop")
SAT_SCOPES: tuple[str, ...] = ("all", "ramp", "step")
ANOMALY_SCOPES: tuple[str, ...] = ("all", "ramp", "step", "offhours", "drop")


def _normalize_episodes(
    alerts: Sequence[tuple[int, int | None] | tuple[str, int, int | None]],
    default_end: int | None,
) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for item in alerts:
        if len(item) == 2:
            s, e = item
        elif len(item) == 3:
            _, s, e = item
        else:
            raise ValueError(f"Expected 2- or 3-tuple alert episode, got {item!r}")
        end = default_end if e is None else int(e)
        if end is None:
            raise ValueError("Open episode requires default_end / n_samples")
        out.append((int(s), end))
    return out


def _summarize_saturation_scope(
    intervals: list[tuple[int, int]],
    episodes: list[tuple[int, int]],
    lookback: int,
    min_per_sample: float,
) -> dict[str, Any]:
    events_total = len(intervals)
    events_detected = 0
    events_warned_before_onset = 0
    leads: list[float] = []

    for o, e in intervals:
        matching = [(a, c) for a, c in episodes if a < e and c > (o - lookback)]
        if not matching:
            continue
        events_detected += 1
        earliest_a = min(a for a, _ in matching)
        lead_samples = min(lookback, max(0, o - earliest_a))
        lead_min = float(lead_samples * min_per_sample)
        if earliest_a < o:
            events_warned_before_onset += 1
        leads.append(lead_min)

    return {
        "events_total": events_total,
        "events_detected": events_detected,
        "events_warned_before_onset": events_warned_before_onset,
        "leads_min": leads,
        "median_lead_min": float(np.median(leads)) if leads else None,
        "p25_lead_min": float(np.percentile(leads, 25)) if leads else None,
    }


def score_saturation(
    alerts: Sequence[tuple[int, int | None] | tuple[str, int, int | None]],
    sat_intervals: Sequence[tuple[int, int]],
    n_samples: int,
    kinds: Sequence[str],
    *,
    interval_s: int = 60,
) -> dict[str, Any]:
    """Score saturation warning episodes against ground-truth saturation intervals."""
    if len(kinds) != len(sat_intervals):
        raise ValueError(
            f"kinds length ({len(kinds)}) must match sat_intervals length ({len(sat_intervals)})"
        )

    episodes = _normalize_episodes(alerts, default_end=n_samples)
    lookback = round(120 * 60 / interval_s)
    lookahead = round(60 * 60 / interval_s)
    min_per_sample = interval_s / 60.0
    days = (n_samples * interval_s) / 86400.0

    tp_episodes = 0
    for a, c in episodes:
        if any(a < e and c > (o - lookback) for o, e in sat_intervals):
            tp_episodes += 1
    total_episodes = len(episodes)
    fp_episodes = total_episodes - tp_episodes

    active_mask = np.zeros(n_samples, dtype=bool)
    for a, c in episodes:
        s = max(0, a)
        e = min(n_samples, c)
        if s < e:
            active_mask[s:e] = True

    sat_mask = np.zeros(n_samples, dtype=bool)
    for o, e in sat_intervals:
        s = max(0, o)
        end = min(n_samples, e)
        if s < end:
            sat_mask[s:end] = True

    sat_within = np.zeros(n_samples, dtype=bool)
    for i in range(n_samples):
        if sat_mask[i : min(n_samples, i + lookahead + 1)].any():
            sat_within[i] = True

    false_alarm_samples = int(np.sum(active_mask & ~sat_within))
    false_alarm_min = float(false_alarm_samples * min_per_sample)

    by_scope: dict[str, dict[str, Any]] = {}
    for scope in SAT_SCOPES:
        if scope == "all":
            scoped = list(sat_intervals)
        else:
            scoped = [iv for iv, k in zip(sat_intervals, kinds) if k == scope]
        by_scope[scope] = _summarize_saturation_scope(scoped, episodes, lookback, min_per_sample)

    return {
        "n_samples": n_samples,
        "days": days,
        "total_episodes": total_episodes,
        "tp_episodes": tp_episodes,
        "fp_episodes": fp_episodes,
        "false_episodes_per_day": (fp_episodes / days) if days > 0 else 0.0,
        "false_alarm_min": false_alarm_min,
        "false_alarm_min_per_day": (false_alarm_min / days) if days > 0 else 0.0,
        "precision": (tp_episodes / total_episodes) if total_episodes > 0 else None,
        "by_scope": by_scope,
    }


def pool_saturation(results: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Pool counts and lead-time lists across multiple runs without averaging medians."""
    days = float(sum(r["days"] for r in results))
    total_episodes = int(sum(r["total_episodes"] for r in results))
    tp_episodes = int(sum(r["tp_episodes"] for r in results))
    fp_episodes = int(sum(r["fp_episodes"] for r in results))
    false_alarm_min = float(sum(r["false_alarm_min"] for r in results))

    by_scope: dict[str, dict[str, Any]] = {}
    for scope in SAT_SCOPES:
        events_total = int(sum(r["by_scope"][scope]["events_total"] for r in results))
        events_detected = int(sum(r["by_scope"][scope]["events_detected"] for r in results))
        events_warned = int(
            sum(r["by_scope"][scope]["events_warned_before_onset"] for r in results)
        )
        leads: list[float] = []
        for r in results:
            leads.extend(r["by_scope"][scope]["leads_min"])
        by_scope[scope] = {
            "events_total": events_total,
            "events_detected": events_detected,
            "events_warned_before_onset": events_warned,
            "leads_min": leads,
            "median_lead_min": float(np.median(leads)) if leads else None,
            "p25_lead_min": float(np.percentile(leads, 25)) if leads else None,
        }

    return {
        "days": days,
        "total_episodes": total_episodes,
        "tp_episodes": tp_episodes,
        "fp_episodes": fp_episodes,
        "false_episodes_per_day": (fp_episodes / days) if days > 0 else 0.0,
        "false_alarm_min": false_alarm_min,
        "false_alarm_min_per_day": (false_alarm_min / days) if days > 0 else 0.0,
        "precision": (tp_episodes / total_episodes) if total_episodes > 0 else None,
        "by_scope": by_scope,
    }


def score_forecast(
    preds: Sequence[float] | np.ndarray,
    truth: Sequence[float] | np.ndarray,
    mask: Sequence[bool] | np.ndarray | None = None,
) -> float | None:
    """Mean absolute error in percentage points of capacity (0..100)."""
    preds_arr = np.asarray(preds, dtype=float)
    truth_arr = np.asarray(truth, dtype=float)
    valid = np.isfinite(preds_arr) & np.isfinite(truth_arr)
    if mask is not None:
        valid &= np.asarray(mask, dtype=bool)
    if not np.any(valid):
        return None
    return float(100.0 * np.mean(np.abs(preds_arr[valid] - truth_arr[valid])))


def score_anomaly(
    alerts: Sequence[tuple[int, int | None] | tuple[str, int, int | None]],
    labels: Sequence[tuple[str, int, int]],
    *,
    n_samples: int | None = None,
    interval_s: int = 60,
) -> dict[str, Any]:
    """Score anomaly detection against ramp/step/offhours/drop labels (benign_* neutral)."""
    default_end = n_samples if n_samples is not None else 10**9
    episodes = _normalize_episodes(alerts, default_end=default_end)
    min_per_sample = interval_s / 60.0

    anomaly_events = [(k, int(s), int(e)) for k, s, e in labels if k in ANOMALY_KINDS]
    benign_events = [(k, int(s), int(e)) for k, s, e in labels if k.startswith("benign_")]

    by_scope: dict[str, dict[str, Any]] = {}
    for scope in ANOMALY_SCOPES:
        scoped = anomaly_events if scope == "all" else [ev for ev in anomaly_events if ev[0] == scope]
        events_total = len(scoped)
        events_detected = 0
        delays: list[float] = []
        for _, s, e in scoped:
            matching = [(a, c) for a, c in episodes if a < e and c > s]
            if not matching:
                continue
            events_detected += 1
            earliest_a = min(a for a, _ in matching)
            delays.append(float(max(0, earliest_a - s) * min_per_sample))
        by_scope[scope] = {
            "events_total": events_total,
            "events_detected": events_detected,
            "detection_rate": (events_detected / events_total) if events_total > 0 else None,
            "delays_min": delays,
            "median_delay_min": float(np.median(delays)) if delays else None,
        }

    false_episodes = 0
    for a, c in episodes:
        hits_anomaly = any(a < e and c > s for _, s, e in anomaly_events)
        if hits_anomaly:
            continue
        hits_benign = any(a < e and c > s for _, s, e in benign_events)
        if not hits_benign:
            false_episodes += 1

    days = (n_samples * interval_s) / 86400.0 if n_samples is not None else None
    return {
        "n_samples": n_samples,
        "days": days,
        "false_episodes": false_episodes,
        "false_episodes_per_day": (false_episodes / days) if (days is not None and days > 0) else None,
        "by_scope": by_scope,
    }


def pool_anomaly(results: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Pool anomaly counts and delays across multiple runs."""
    has_days = all(r["days"] is not None for r in results) and len(results) > 0
    days = float(sum(r["days"] for r in results)) if has_days else None
    false_episodes = int(sum(r["false_episodes"] for r in results))

    by_scope: dict[str, dict[str, Any]] = {}
    for scope in ANOMALY_SCOPES:
        events_total = int(sum(r["by_scope"][scope]["events_total"] for r in results))
        events_detected = int(sum(r["by_scope"][scope]["events_detected"] for r in results))
        delays: list[float] = []
        for r in results:
            delays.extend(r["by_scope"][scope]["delays_min"])
        by_scope[scope] = {
            "events_total": events_total,
            "events_detected": events_detected,
            "detection_rate": (events_detected / events_total) if events_total > 0 else None,
            "delays_min": delays,
            "median_delay_min": float(np.median(delays)) if delays else None,
        }

    return {
        "days": days,
        "false_episodes": false_episodes,
        "false_episodes_per_day": (false_episodes / days) if (days is not None and days > 0) else None,
        "by_scope": by_scope,
    }
