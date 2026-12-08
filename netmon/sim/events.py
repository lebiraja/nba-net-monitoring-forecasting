"""Synthetic traffic anomaly and saturation event definitions and schedulers."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

MINUTES_PER_DAY = 1440
MIN_EVENT_GAP = 90

_EVAL_COUNTS_7D: tuple[tuple[str, int], ...] = (
    ("offhours", 2),
    ("drop", 2),
    ("ramp", 4),
    ("benign_ramp", 3),
    ("step", 2),
    ("benign_burst", 6),
)


@dataclass(frozen=True)
class Event:
    kind: str
    start: int
    duration: int
    peak: float


def apply_event(
    demand: np.ndarray,
    ev: Event,
    rng: np.random.Generator,
) -> np.ndarray:
    """Return a copy of ``demand`` with ``ev`` applied."""
    del rng  # reserved for signature compatibility / future jitter
    out = np.array(demand, dtype=float, copy=True)
    s = max(0, ev.start)
    e = min(len(out), ev.start + ev.duration)
    if s >= e:
        return out
    dur = e - s

    if ev.kind == "ramp":
        hold_len = max(10, min(30, dur // 5)) if dur > 12 else max(1, dur // 3)
        ramp_len = max(1, dur - hold_len)
        target = max(ev.peak, 1.02)
        for k in range(dur):
            frac = (k + 1) / ramp_len if k < ramp_len else 1.0
            if out[s + k] < target:
                out[s + k] = out[s + k] + (target - out[s + k]) * frac
    elif ev.kind == "step":
        ramp_len = min(2, max(1, dur // 4))
        target = max(ev.peak, 1.02)
        for k in range(dur):
            frac = (k + 1) / ramp_len if k < ramp_len else 1.0
            if out[s + k] < target:
                out[s + k] = out[s + k] + (target - out[s + k]) * frac
    elif ev.kind == "benign_ramp":
        peak_target = min(0.88, ev.peak)
        mid = (dur - 1) / 2.0
        raw_env = np.array([max(0.0, 1.0 - abs(k - mid) / (mid + 1.0)) for k in range(dur)], dtype=float)
        env = raw_env / raw_env.max()
        for k in range(dur):
            if out[s + k] < peak_target:
                out[s + k] = min(0.92, out[s + k] + (peak_target - out[s + k]) * env[k])
    elif ev.kind == "benign_burst":
        peak_target = min(0.97, ev.peak)
        if dur <= 2:
            env = np.ones(dur, dtype=float)
        elif dur == 3:
            env = np.array([0.55, 1.0, 0.55], dtype=float)
        else:
            env = np.full(dur, 0.5, dtype=float)
            env[dur // 2 - 1] = 1.0
            env[dur // 2] = 1.0
        for k in range(dur):
            if out[s + k] < peak_target:
                val = out[s + k] + (peak_target - out[s + k]) * env[k]
                if env[k] < 1.0:
                    val = min(0.90, val)
                out[s + k] = val
    elif ev.kind == "offhours":
        out[s:e] = np.minimum(0.90, out[s:e] + ev.peak)
    elif ev.kind == "drop":
        factor = min(0.18, max(0.02, ev.peak))
        out[s:e] = out[s:e] * factor
    else:
        raise ValueError(f"Unknown event kind: {ev.kind!r}")

    return out


def _sample_event_spec(kind: str, rng: np.random.Generator) -> tuple[int, float, int, int]:
    """Return ``(duration, peak, day_win_start, day_win_end)`` for ``kind``."""
    if kind == "ramp":
        ramp_len = int(rng.integers(30, 121))
        hold_len = int(rng.integers(10, 31))
        return ramp_len + hold_len, float(rng.uniform(1.01, 1.05)), 7 * 60, 22 * 60
    if kind == "step":
        ramp_len = int(rng.integers(1, 3))
        hold_len = int(rng.integers(15, 41))
        return ramp_len + hold_len, float(rng.uniform(1.01, 1.05)), 7 * 60, 22 * 60
    if kind == "benign_ramp":
        return int(rng.integers(30, 91)), float(rng.uniform(0.75, 0.88)), 7 * 60, 22 * 60
    if kind == "benign_burst":
        return int(rng.integers(1, 5)), float(rng.uniform(0.80, 0.97)), 7 * 60, 22 * 60
    if kind == "offhours":
        return int(rng.integers(20, 61)), float(rng.uniform(0.25, 0.40)), 0, 5 * 60
    if kind == "drop":
        return int(rng.integers(10, 41)), float(rng.uniform(0.08, 0.18)), 8 * 60, 18 * 60
    raise ValueError(f"Unknown event kind: {kind!r}")


def _fits_without_conflict(start: int, duration: int, placed: list[Event]) -> bool:
    end = start + duration
    for ev in placed:
        ev_end = ev.start + ev.duration
        if not (end + MIN_EVENT_GAP <= ev.start or ev_end + MIN_EVENT_GAP <= start):
            return False
    return True


def schedule_eval(rng: np.random.Generator, days: int) -> list[Event]:
    """Schedule non-overlapping eval events across ``days`` with >= 90-sample gaps."""
    if days <= 0:
        return []
    total = days * MINUTES_PER_DAY
    specs: list[str] = []
    for kind, base_count in _EVAL_COUNTS_7D:
        count = base_count if days == 7 else max(0, round(base_count * days / 7.0))
        specs.extend([kind] * count)

    for _ in range(25):
        placed: list[Event] = []
        ok = True
        for kind in specs:
            dur, peak, w_start, w_end = _sample_event_spec(kind, rng)
            if dur > w_end - w_start:
                dur = w_end - w_start
            found = False
            for _ in range(400):
                day = int(rng.integers(0, days))
                offset = int(rng.integers(w_start, w_end - dur + 1))
                start = day * MINUTES_PER_DAY + offset
                if start + dur <= total and _fits_without_conflict(start, dur, placed):
                    placed.append(Event(kind=kind, start=start, duration=dur, peak=peak))
                    found = True
                    break
            if not found:
                # Deterministic fallback scan in randomized day order
                for day in rng.permutation(days):
                    for offset in range(w_start, w_end - dur + 1, 5):
                        start = int(day) * MINUTES_PER_DAY + offset
                        if start + dur <= total and _fits_without_conflict(start, dur, placed):
                            placed.append(Event(kind=kind, start=start, duration=dur, peak=peak))
                            found = True
                            break
                    if found:
                        break
            if not found:
                ok = False
                break
        if ok:
            placed.sort(key=lambda ev: ev.start)
            return placed

    raise RuntimeError(f"Could not place all eval events across {days} days without conflict")


def schedule_demo() -> list[Event]:
    """Return the fixed one-day demo event schedule."""
    return [
        Event(kind="benign_burst", start=9 * 60 + 30, duration=3, peak=0.88),
        Event(kind="benign_ramp", start=11 * 60, duration=60, peak=0.82),
        Event(kind="ramp", start=14 * 60, duration=95, peak=1.02),
        Event(kind="drop", start=20 * 60, duration=25, peak=0.12),
    ]
