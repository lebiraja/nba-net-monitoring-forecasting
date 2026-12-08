"""Synthetic diurnal profile and background demand generator."""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import datetime

import numpy as np


def diurnal(minute_of_day: np.ndarray | Sequence[float] | float) -> np.ndarray:
    """Return smooth periodic daily utilisation baseline (~0.10 night, ~0.55 daytime peaks)."""
    h = (np.asarray(minute_of_day, dtype=float) % 1440.0) / 60.0
    d_morning = np.minimum(np.abs(h - 11.0), 24.0 - np.abs(h - 11.0))
    d_afternoon = np.minimum(np.abs(h - 16.0), 24.0 - np.abs(h - 16.0))
    return (
        0.10
        + 0.42 * np.exp(-((d_morning / 3.0) ** 2))
        + 0.42 * np.exp(-((d_afternoon / 3.2) ** 2))
    )


def base_demand(
    times: Sequence[datetime],
    rng: np.random.Generator,
    noise_scale: float = 1.0,
) -> np.ndarray:
    """Generate background link demand over ``times`` with weekday factor and AR(1) noise."""
    n = len(times)
    if n == 0:
        return np.empty(0, dtype=float)

    minute_of_day = np.fromiter(
        (t.hour * 60 + t.minute for t in times),
        dtype=float,
        count=n,
    )
    weekday_factor = np.fromiter(
        (1.0 if t.weekday() < 5 else 0.5 for t in times),
        dtype=float,
        count=n,
    )

    phi = 0.9
    sigma_stat = 0.05 * float(noise_scale)
    noise = np.zeros(n, dtype=float)
    if sigma_stat > 0.0:
        sigma_eps = sigma_stat * math.sqrt(1.0 - phi * phi)
        noise[0] = float(rng.normal(0.0, sigma_stat))
        eps = rng.normal(0.0, sigma_eps, size=n - 1)
        for i in range(1, n):
            noise[i] = phi * noise[i - 1] + eps[i - 1]

    demand = diurnal(minute_of_day) * weekday_factor * (1.0 + noise)
    return np.maximum(0.0, demand)
