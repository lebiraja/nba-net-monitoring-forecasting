"""Shared domain contracts and saturation ground-truth helper."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal, Protocol

EPOCH_HISTORY = datetime(2026, 1, 1, tzinfo=UTC)
EPOCH_TEST = datetime(2026, 1, 15, tzinfo=UTC)
SAT_THRESHOLD = 0.95
SAT_MIN_SAMPLES = 3
SAT_MERGE_GAP = 10


@dataclass(frozen=True)
class Sample:
    time: datetime
    util: float


@dataclass(frozen=True)
class Forecast:
    made_at: datetime
    target_time: datetime
    horizon: int
    util_pred: float
    method: str
    util_low: float | None = None
    util_high: float | None = None


@dataclass(frozen=True)
class AlertEvent:
    action: Literal["raise", "clear"]
    method: str
    kind: str
    time: datetime          # time of the sample that caused it
    raised_at: datetime     # same as time for "raise"; identifies the episode on "clear"
    value: float
    eta: datetime | None = None
    detail: dict = field(default_factory=dict)


@dataclass
class Output:
    alerts: list[AlertEvent] = field(default_factory=list)
    forecasts: list[Forecast] = field(default_factory=list)


class Detector(Protocol):
    method: str

    def update(self, sample: Sample) -> Output: ...


def saturation_intervals(
    utils: Sequence[float],
    threshold: float = SAT_THRESHOLD,
    min_len: int = SAT_MIN_SAMPLES,
    merge_gap: int = SAT_MERGE_GAP,
) -> list[tuple[int, int]]:
    """Return half-open index ranges [start, end) of saturation.

    Contiguous runs with ``util >= threshold`` of length at least ``min_len``
    are kept, and adjacent kept runs separated by fewer than ``merge_gap``
    samples (``next_start - prev_end < merge_gap``) are merged.
    """
    runs: list[tuple[int, int]] = []
    start: int | None = None
    for idx, val in enumerate(utils):
        if val >= threshold:
            if start is None:
                start = idx
        elif start is not None:
            if idx - start >= min_len:
                runs.append((start, idx))
            start = None
    if start is not None and len(utils) - start >= min_len:
        runs.append((start, len(utils)))

    if not runs:
        return []

    merged: list[tuple[int, int]] = [runs[0]]
    for s, e in runs[1:]:
        prev_s, prev_e = merged[-1]
        if s - prev_e < merge_gap:
            merged[-1] = (prev_s, e)
        else:
            merged.append((s, e))
    return merged
