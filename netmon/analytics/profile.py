"""Daily utilisation profile for causal residual detrending and anomaly scoring."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

import numpy as np

from netmon.contracts import Sample

MINUTES_PER_DAY = 1440
SMOOTH_HALF_WINDOW = 7  # 15-minute centred window: [-7, +7]
BUCKET_MINUTES = 30
NUM_BUCKETS = MINUTES_PER_DAY // BUCKET_MINUTES


def _to_utc(t: datetime) -> datetime:
    if t.tzinfo is None:
        return t
    return t.astimezone(UTC)


def _minute_and_weekend(t: datetime) -> tuple[int, bool]:
    tu = _to_utc(t)
    return tu.hour * 60 + tu.minute, tu.weekday() >= 5


def _circular_smooth(raw: np.ndarray, fallback: np.ndarray | None = None) -> np.ndarray:
    """Smooth a 1440-element daily curve with a 15-minute centred circular window."""
    out = np.empty(MINUTES_PER_DAY, dtype=float)
    offsets = np.arange(-SMOOTH_HALF_WINDOW, SMOOTH_HALF_WINDOW + 1)
    for m in range(MINUTES_PER_DAY):
        vals = raw[(m + offsets) % MINUTES_PER_DAY]
        valid = vals[~np.isnan(vals)]
        if valid.size > 0:
            out[m] = float(np.mean(valid))
        elif fallback is not None:
            out[m] = float(fallback[m])
        else:
            out[m] = 0.0
    return out


def _mad_of(values: Sequence[float]) -> float:
    arr = np.asarray(values, dtype=float)
    med = float(np.median(arr))
    return float(np.median(np.abs(arr - med)))


class DailyProfile:
    """Weekday/weekend daily expected utilisation and 30-minute residual MAD."""

    def __init__(
        self,
        weekday_curve: np.ndarray,
        weekend_curve: np.ndarray,
        weekday_mad: np.ndarray,
        weekend_mad: np.ndarray,
        *,
        is_empty: bool = False,
    ) -> None:
        self._weekday_curve = weekday_curve
        self._weekend_curve = weekend_curve
        self._weekday_mad = weekday_mad
        self._weekend_mad = weekend_mad
        self.is_empty = is_empty

    @classmethod
    def empty(cls) -> DailyProfile:
        """Return an empty profile where expected(t) == 0 and mad(t) == 0."""
        zeros_curve = np.zeros(MINUTES_PER_DAY, dtype=float)
        zeros_mad = np.zeros(NUM_BUCKETS, dtype=float)
        return cls(zeros_curve, zeros_curve, zeros_mad, zeros_mad, is_empty=True)

    @classmethod
    def fit(cls, history: Sequence[Sample]) -> DailyProfile:
        """Fit weekday/weekend median curves and 30-minute bucket MADs from history."""
        if not history:
            return cls.empty()

        all_buckets: list[list[float]] = [[] for _ in range(MINUTES_PER_DAY)]
        wd_buckets: list[list[float]] = [[] for _ in range(MINUTES_PER_DAY)]
        we_buckets: list[list[float]] = [[] for _ in range(MINUTES_PER_DAY)]

        for sample in history:
            minute, is_we = _minute_and_weekend(sample.time)
            val = float(sample.util)
            all_buckets[minute].append(val)
            if is_we:
                we_buckets[minute].append(val)
            else:
                wd_buckets[minute].append(val)

        global_med = float(np.median([float(s.util) for s in history]))
        all_raw = np.array(
            [float(np.median(b)) if b else np.nan for b in all_buckets],
            dtype=float,
        )
        overall_curve = _circular_smooth(
            all_raw,
            fallback=np.full(MINUTES_PER_DAY, global_med, dtype=float),
        )

        has_wd = any(wd_buckets)
        has_we = any(we_buckets)

        if has_wd:
            wd_raw = np.array(
                [float(np.median(b)) if b else np.nan for b in wd_buckets],
                dtype=float,
            )
            weekday_curve = _circular_smooth(wd_raw, fallback=overall_curve)
        else:
            weekday_curve = overall_curve.copy()

        if has_we:
            we_raw = np.array(
                [float(np.median(b)) if b else np.nan for b in we_buckets],
                dtype=float,
            )
            weekend_curve = _circular_smooth(we_raw, fallback=overall_curve)
        else:
            weekend_curve = overall_curve.copy()

        # Compute residual MAD per 30-minute bucket.
        all_res: list[float] = []
        all_res_buckets: list[list[float]] = [[] for _ in range(NUM_BUCKETS)]
        wd_res_buckets: list[list[float]] = [[] for _ in range(NUM_BUCKETS)]
        we_res_buckets: list[list[float]] = [[] for _ in range(NUM_BUCKETS)]

        for sample in history:
            minute, is_we = _minute_and_weekend(sample.time)
            exp = float(weekend_curve[minute] if is_we else weekday_curve[minute])
            res = float(sample.util) - exp
            bidx = minute // BUCKET_MINUTES
            all_res.append(res)
            all_res_buckets[bidx].append(res)
            if is_we:
                we_res_buckets[bidx].append(res)
            else:
                wd_res_buckets[bidx].append(res)

        global_mad = _mad_of(all_res)
        overall_mad = np.array(
            [_mad_of(b) if b else global_mad for b in all_res_buckets],
            dtype=float,
        )
        weekday_mad = np.array(
            [_mad_of(b) if b else float(overall_mad[i]) for i, b in enumerate(wd_res_buckets)],
            dtype=float,
        )
        weekend_mad = np.array(
            [_mad_of(b) if b else float(overall_mad[i]) for i, b in enumerate(we_res_buckets)],
            dtype=float,
        )

        return cls(
            weekday_curve=weekday_curve,
            weekend_curve=weekend_curve,
            weekday_mad=weekday_mad,
            weekend_mad=weekend_mad,
            is_empty=False,
        )

    def expected(self, t: datetime) -> float:
        """Return expected baseline utilisation at timestamp ``t``."""
        if self.is_empty:
            return 0.0
        minute, is_we = _minute_and_weekend(t)
        curve = self._weekend_curve if is_we else self._weekday_curve
        return float(curve[minute])

    def mad(self, t: datetime) -> float:
        """Return unscaled residual MAD for the 30-minute bucket of ``t``."""
        if self.is_empty:
            return 0.0
        minute, is_we = _minute_and_weekend(t)
        mads = self._weekend_mad if is_we else self._weekday_mad
        return float(mads[minute // BUCKET_MINUTES])
