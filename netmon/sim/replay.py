"""Database replay runner stub (full implementation owned by mon-data)."""

from __future__ import annotations

import threading


def run_replay(
    scenario: str,
    seed: int,
    speed: float,
    stop_event: threading.Event,
) -> None:
    """Run a synthetic replay into the database until completion or ``stop_event`` is set."""
    raise NotImplementedError("run_replay is implemented by mon-data")
