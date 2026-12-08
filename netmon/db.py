"""Database connection and service heartbeat helpers."""

from __future__ import annotations

from pathlib import Path

import psycopg

from netmon.config import db_dsn


def connect() -> psycopg.Connection:
    """Open a new psycopg connection using environment configuration."""
    return psycopg.connect(db_dsn())


def heartbeat(path: str = "/tmp/heartbeat") -> None:
    """Update the mtime of ``path`` to signal service liveness."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.touch()
