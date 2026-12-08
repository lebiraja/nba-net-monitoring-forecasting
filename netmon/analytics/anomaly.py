"""Robust z-score anomaly detector against the fitted daily profile."""

from __future__ import annotations

from datetime import datetime

from netmon.analytics.episode import Episode
from netmon.analytics.profile import DailyProfile
from netmon.config import Params
from netmon.contracts import AlertEvent, Output, Sample


class RobustZ:
    """Detect positive and negative anomalies using MAD-scaled profile residuals."""

    method = "robust_z"

    def __init__(self, params: Params, profile: DailyProfile) -> None:
        self.params = params
        self.profile = profile
        self._episodes: dict[str, Episode] = {
            "anomaly_high": Episode(confirm=params.anomaly_confirm, clear=params.warn_clear),
            "anomaly_low": Episode(confirm=params.anomaly_confirm, clear=params.warn_clear),
        }
        self._raised_at: dict[str, datetime | None] = {
            "anomaly_high": None,
            "anomaly_low": None,
        }

    def update(self, sample: Sample) -> Output:
        if self.profile.is_empty:
            return Output()

        exp = self.profile.expected(sample.time)
        mad = self.profile.mad(sample.time)
        scale = max(1.4826 * mad, self.params.mad_floor)
        z = (float(sample.util) - exp) / scale

        half_z = self.params.anomaly_z / 2.0
        checks = (
            ("anomaly_high", z > self.params.anomaly_z, z < half_z),
            ("anomaly_low", z < -self.params.anomaly_z, z > -half_z),
        )

        alerts: list[AlertEvent] = []
        for kind, cond, clear_cond in checks:
            action = self._episodes[kind].step(cond, clear_condition=clear_cond)
            if action == "raise":
                self._raised_at[kind] = sample.time
                alerts.append(
                    AlertEvent(
                        action="raise",
                        method=self.method,
                        kind=kind,
                        time=sample.time,
                        raised_at=sample.time,
                        value=float(sample.util),
                        eta=None,
                        detail={"z": round(z, 3), "expected": round(exp, 4)},
                    )
                )
            elif action == "clear" and self._raised_at[kind] is not None:
                alerts.append(
                    AlertEvent(
                        action="clear",
                        method=self.method,
                        kind=kind,
                        time=sample.time,
                        raised_at=self._raised_at[kind],
                        value=float(sample.util),
                        eta=None,
                    )
                )
                self._raised_at[kind] = None

        return Output(alerts=alerts)
