"""Causal saturation forecasters: damped Theil-Sen residual trend and OLS linear baseline."""

from __future__ import annotations

from collections import deque
from datetime import datetime, timedelta

import numpy as np
from scipy.stats import theilslopes

from netmon.analytics.episode import Episode
from netmon.analytics.profile import DailyProfile
from netmon.config import Params
from netmon.contracts import SAT_THRESHOLD, AlertEvent, Forecast, Output, Sample


class _BaseForecaster:
    """Shared windowing, gap-clearing, warning episode, and forecast emission logic."""

    method: str

    def __init__(self, params: Params) -> None:
        self.params = params
        self._window: deque[tuple[datetime, float]] = deque(maxlen=params.window)
        self._last_time: datetime | None = None
        self._episode = Episode(confirm=params.warn_confirm, clear=params.warn_clear)
        self._raised_at: datetime | None = None
        self._max_h = max(params.horizon, max(params.forecast_horizons, default=0))

    def _clear_window_on_gap(self, sample_time: datetime) -> None:
        if self._last_time is not None:
            dt_s = (sample_time - self._last_time).total_seconds()
            if dt_s > 2.0 * self.params.interval_s:
                self._window.clear()
        self._last_time = sample_time

    def _window_x(self) -> np.ndarray:
        t0 = self._window[0][0]
        inv = 1.0 / float(self.params.interval_s)
        return np.array([(t - t0).total_seconds() * inv for t, _ in self._window], dtype=float)

    def _predict_curve(
        self, sample: Sample, x: np.ndarray
    ) -> dict[int, tuple[float, float | None, float | None]]:
        raise NotImplementedError

    def update(self, sample: Sample) -> Output:
        self._clear_window_on_gap(sample.time)
        self._window.append((sample.time, float(sample.util)))

        if len(self._window) < self.params.window:
            return Output()

        x = self._window_x()
        preds = self._predict_curve(sample, x)

        forecasts = [
            Forecast(
                made_at=sample.time,
                target_time=sample.time + timedelta(seconds=h * self.params.interval_s),
                horizon=h,
                util_pred=preds[h][0],
                method=self.method,
                util_low=preds[h][1],
                util_high=preds[h][2],
            )
            for h in self.params.forecast_horizons
        ]

        first_sat_h: int | None = None
        for h in range(1, self.params.horizon + 1):
            if preds[h][0] >= SAT_THRESHOLD:
                first_sat_h = h
                break

        already_sat = sample.util >= SAT_THRESHOLD
        warn_cond = already_sat or (
            first_sat_h is not None and sample.util >= self.params.min_util
        )

        alerts: list[AlertEvent] = []
        action = self._episode.step(warn_cond)
        if action == "raise":
            self._raised_at = sample.time
            if already_sat:
                eta = sample.time
            elif first_sat_h is not None:
                eta = sample.time + timedelta(seconds=first_sat_h * self.params.interval_s)
            else:
                eta = None
            alerts.append(
                AlertEvent(
                    action="raise",
                    method=self.method,
                    kind="saturation_warning",
                    time=sample.time,
                    raised_at=sample.time,
                    value=float(sample.util),
                    eta=eta,
                    detail={"eta_horizon": 0 if already_sat else first_sat_h},
                )
            )
        elif action == "clear" and self._raised_at is not None:
            alerts.append(
                AlertEvent(
                    action="clear",
                    method=self.method,
                    kind="saturation_warning",
                    time=sample.time,
                    raised_at=self._raised_at,
                    value=float(sample.util),
                    eta=None,
                )
            )
            self._raised_at = None

        return Output(alerts=alerts, forecasts=forecasts)


class TrendForecaster(_BaseForecaster):
    """Profile-detrended damped Theil-Sen residual forecaster (``method='forecast'``)."""

    method = "forecast"

    def __init__(self, params: Params, profile: DailyProfile) -> None:
        super().__init__(params)
        self.profile = profile
        # Precompute cumulative damped sums sum(phi^k, k=1..h).
        phi_powers = np.cumprod(np.full(self._max_h, params.phi, dtype=float))
        self._damped_sums = np.cumsum(phi_powers)

    def _predict_curve(
        self, sample: Sample, x: np.ndarray
    ) -> dict[int, tuple[float, float | None, float | None]]:
        residuals = np.array(
            [u - self.profile.expected(t) for t, u in self._window],
            dtype=float,
        )
        res = theilslopes(residuals, x, 0.90)
        low_s = float(res.low_slope)
        high_s = float(res.high_slope)
        if not np.isnan(low_s) and not np.isnan(high_s) and (low_s > 0.0 or high_s < 0.0):
            slope = float(res.slope)
        else:
            slope = 0.0

        eff_low_s = slope if np.isnan(low_s) else min(low_s, slope)
        eff_high_s = slope if np.isnan(high_s) else max(high_s, slope)

        lw = min(self.params.level_window, len(residuals))
        x_now = float(x[-1])
        detrended = residuals[-lw:] - slope * (x[-lw:] - x_now)
        level = float(np.median(detrended))

        preds: dict[int, tuple[float, float | None, float | None]] = {}
        for h in range(1, self._max_h + 1):
            t_future = sample.time + timedelta(seconds=h * self.params.interval_s)
            s_future = self.profile.expected(t_future)
            damped = float(self._damped_sums[h - 1])
            base = s_future + level
            pred = float(np.clip(base + slope * damped, 0.0, 1.0))
            low_val = float(np.clip(base + eff_low_s * damped, 0.0, 1.0))
            high_val = float(np.clip(base + eff_high_s * damped, 0.0, 1.0))
            preds[h] = (pred, min(low_val, pred), max(high_val, pred))
        return preds


class LinearForecaster(_BaseForecaster):
    """Ordinary least-squares linear extrapolation baseline (``method='linear'``)."""

    method = "linear"

    def _predict_curve(
        self, sample: Sample, x: np.ndarray
    ) -> dict[int, tuple[float, float | None, float | None]]:
        u = np.array([val for _, val in self._window], dtype=float)
        xm = float(np.mean(x))
        um = float(np.mean(u))
        dx = x - xm
        denom = float(np.dot(dx, dx))
        slope = float(np.dot(dx, u - um) / denom) if denom > 0.0 else 0.0
        intercept = um - slope * xm

        x_now = float(x[-1])
        preds: dict[int, tuple[float, float | None, float | None]] = {}
        for h in range(1, self._max_h + 1):
            val = intercept + slope * (x_now + h)
            preds[h] = (float(np.clip(val, 0.0, 1.0)), None, None)
        return preds
