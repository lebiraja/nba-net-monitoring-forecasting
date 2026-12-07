"""Configuration loader and database DSN builder."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote_plus

import yaml


@dataclass(frozen=True)
class Params:
    interval_s: int
    window: int
    horizon: int
    level_window: int
    phi: float
    warn_confirm: int
    warn_clear: int
    min_util: float
    anomaly_z: float
    anomaly_confirm: int
    mad_floor: float
    forecast_horizons: tuple[int, ...]


def load_params(source: str, path: str = "config/params.yaml") -> Params:
    """Load algorithm parameters for ``source`` ('synthetic' or 'live')."""
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or source not in raw:
        raise KeyError(f"Unknown parameter source {source!r} in {path}")
    cfg = raw[source]
    return Params(
        interval_s=int(cfg["interval_s"]),
        window=int(cfg["window"]),
        horizon=int(cfg["horizon"]),
        level_window=int(cfg["level_window"]),
        phi=float(cfg["phi"]),
        warn_confirm=int(cfg["warn_confirm"]),
        warn_clear=int(cfg["warn_clear"]),
        min_util=float(cfg["min_util"]),
        anomaly_z=float(cfg["anomaly_z"]),
        anomaly_confirm=int(cfg["anomaly_confirm"]),
        mad_floor=float(cfg["mad_floor"]),
        forecast_horizons=tuple(int(h) for h in cfg["forecast_horizons"]),
    )


def db_dsn() -> str:
    """Build a PostgreSQL connection DSN from environment variables."""
    user = quote_plus(os.environ["POSTGRES_USER"])
    password = quote_plus(os.environ["POSTGRES_PASSWORD"])
    db = quote_plus(os.environ["POSTGRES_DB"])
    host = os.environ.get("PGHOST", "timescaledb")
    port = os.environ.get("PGPORT", "5432")
    return f"postgresql://{user}:{password}@{host}:{port}/{db}"
