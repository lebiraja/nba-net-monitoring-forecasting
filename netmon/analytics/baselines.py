"""Static utilisation threshold baseline detectors."""

from __future__ import annotations

from datetime import datetime

from netmon.analytics.episode import Episode
from netmon.config import Params
from netmon.contracts import AlertEvent, Output, Sample

THRESHOLD_SPECS: tuple[tuple[float, int], ...] = (
    (0.80, 1),
    (0.80, 5),
    (0.90, 1),
    (0.90, 5),
)


class Threshold:
    """Raise ``threshold`` alert when ``util >= level`` for ``n`` consecutive samples."""

    def __init__(self, level: float, n: int, params: Params) -> None:
        self.level = float(level)
        self.n = int(n)
        self.params = params
        self.method = f"thr{round(self.level * 100)}_{self.n}"
        self._episode = Episode(confirm=self.n, clear=params.warn_clear)
        self._raised_at: datetime | None = None

    def update(self, sample: Sample) -> Output:
        action = self._episode.step(float(sample.util) >= self.level)
        if action == "raise":
            self._raised_at = sample.time
            return Output(
                alerts=[
                    AlertEvent(
                        action="raise",
                        method=self.method,
                        kind="threshold",
                        time=sample.time,
                        raised_at=sample.time,
                        value=float(sample.util),
                        eta=None,
                        detail={"level": self.level, "confirm": self.n},
                    )
                ]
            )
        if action == "clear" and self._raised_at is not None:
            ev = AlertEvent(
                action="clear",
                method=self.method,
                kind="threshold",
                time=sample.time,
                raised_at=self._raised_at,
                value=float(sample.util),
                eta=None,
            )
            self._raised_at = None
            return Output(alerts=[ev])
        return Output()
