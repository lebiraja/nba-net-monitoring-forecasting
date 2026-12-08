"""Detector composition and unified causal update engine."""

from __future__ import annotations

from collections.abc import Sequence

from netmon.analytics.anomaly import RobustZ
from netmon.analytics.baselines import THRESHOLD_SPECS, Threshold
from netmon.analytics.forecast import LinearForecaster, TrendForecaster
from netmon.analytics.profile import DailyProfile
from netmon.config import Params
from netmon.contracts import AlertEvent, Detector, Forecast, Output, Sample


def build_detectors(params: Params, profile: DailyProfile) -> list[Detector]:
    """Instantiate all online forecasting, baseline, and anomaly detectors."""
    detectors: list[Detector] = [
        TrendForecaster(params, profile),
        LinearForecaster(params),
    ]
    for level, confirm in THRESHOLD_SPECS:
        detectors.append(Threshold(level, confirm, params))
    detectors.append(RobustZ(params, profile))
    return detectors


class Engine:
    """Fits a daily profile on history and steps all detectors causally."""

    def __init__(self, params: Params, history: Sequence[Sample] = ()) -> None:
        self.params = params
        self.profile = DailyProfile.fit(history) if history else DailyProfile.empty()
        self.detectors = build_detectors(params, self.profile)

    def update(self, sample: Sample) -> Output:
        """Advance every detector by one sample and aggregate outputs."""
        alerts: list[AlertEvent] = []
        forecasts: list[Forecast] = []
        for det in self.detectors:
            out = det.update(sample)
            alerts.extend(out.alerts)
            forecasts.extend(out.forecasts)
        return Output(alerts=alerts, forecasts=forecasts)
