"""Synthetic NetFlow record generation per sample."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

import numpy as np

BG_HOSTS: tuple[tuple[str, str, int, int, float], ...] = (
    ("192.0.2.10", "198.51.100.10", 6, 443, 0.40),
    ("192.0.2.11", "198.51.100.20", 6, 443, 0.25),
    ("192.0.2.12", "198.51.100.30", 17, 53, 0.20),
    ("192.0.2.13", "198.51.100.40", 6, 80, 0.15),
)
INJ_HOST: tuple[str, str, int, int] = ("192.0.2.200", "198.51.100.200", 6, 873)


def make_flows(
    times: Sequence[datetime],
    util: Sequence[float] | np.ndarray,
    injected: Sequence[float] | np.ndarray,
    capacity_bps: float,
    rng: np.random.Generator,
) -> list[dict]:
    """Build flow dictionaries per sample summing to ``bps * interval / 8`` within 1%."""
    n = len(times)
    if n == 0:
        return []
    interval_s = (times[1] - times[0]).total_seconds() if n >= 2 else 60.0
    base_weights = np.array([row[4] for row in BG_HOSTS], dtype=float)
    flows: list[dict] = []

    for i in range(n):
        t = times[i]
        u = float(util[i])
        inj = float(injected[i])
        total_octets = int(round(u * capacity_bps * interval_s / 8.0))
        if total_octets <= 0:
            continue

        inj_frac = min(1.0, max(0.0, inj / u)) if (u > 0.0 and inj > 0.0) else 0.0
        inj_octets = int(round(total_octets * inj_frac))
        bg_octets = total_octets - inj_octets

        jitter = rng.uniform(0.92, 1.08, size=len(BG_HOSTS))
        weights = base_weights * jitter
        weights /= weights.sum()

        remaining = bg_octets
        for idx, (src, dst, proto, port, _) in enumerate(BG_HOSTS):
            if idx == len(BG_HOSTS) - 1:
                octs = remaining
            else:
                octs = int(round(bg_octets * float(weights[idx])))
                octs = min(octs, remaining)
                remaining -= octs
            if octs > 0:
                flows.append(
                    {
                        "time": t,
                        "octets": octs,
                        "packets": max(1, octs // 1000),
                        "src_host": src,
                        "dst_host": dst,
                        "proto": proto,
                        "dst_port": port,
                    }
                )

        if inj_octets > 0:
            src, dst, proto, port = INJ_HOST
            flows.append(
                {
                    "time": t,
                    "octets": inj_octets,
                    "packets": max(1, inj_octets // 1200),
                    "src_host": src,
                    "dst_host": dst,
                    "proto": proto,
                    "dst_port": port,
                }
            )

    return flows
