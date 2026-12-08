"""FastAPI web server and JSON API for the netmon dashboard."""

from __future__ import annotations

import csv
import logging
import math
import os
import threading
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import netmon.db as db_mod
import netmon.sim.replay as replay_mod
from netmon.config import load_params
from netmon.contracts import SAT_THRESHOLD

logger = logging.getLogger(__name__)
REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_EVAL_CSV = REPO_ROOT / "results" / "eval_metrics.csv"

METHODS_ORDER = ("forecast", "linear", "thr80_1", "thr80_5", "thr90_1", "thr90_5", "robust_z")


def _iso_utc(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"Invalid ISO timestamp: {ts}") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt


def _default_replay_speed() -> float:
    raw = (os.environ.get("REPLAY_SPEED") or "").strip()
    if not raw:
        return 600.0
    try:
        val = float(raw)
        if math.isfinite(val) and val > 0:
            return val
    except ValueError:
        pass
    return 600.0


def _finite_float(val: Any) -> float | None:
    if val is None:
        return None
    f = float(val)
    return f if math.isfinite(f) else None


def _connect_or_503():
    try:
        return db_mod.connect()
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc


def _resolve_dist_dir() -> Path | None:
    candidates = [
        os.environ.get("NETMON_WEB_DIST", ""),
        "/srv/web/dist",
        str(Path(__file__).resolve().parents[2] / "web" / "dist"),
    ]
    for raw in candidates:
        if not raw:
            continue
        p = Path(raw)
        if (p / "index.html").is_file():
            return p
    return None


class ReplayStartRequest(BaseModel):
    scenario: str = Field(default="demo", pattern="^(demo|eval)$")
    seed: int = Field(default=7, ge=0)
    speed: float = Field(default_factory=_default_replay_speed, gt=0.0, le=100000.0)


class ReplayResetRequest(BaseModel):
    run_id: str | None = None


class ReplayManager:
    """Thread-safe lifecycle controller for a single active synthetic replay."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop_event: threading.Event | None = None
        self.scenario: str | None = None
        self.seed: int | None = None
        self.speed: float | None = None
        self.run_id: str | None = None
        self.error: str | None = None

    def _stop_locked(self, timeout: float = 2.0) -> None:
        if self._stop_event is not None:
            self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=timeout)
        self._thread = None
        self._stop_event = None

    def start(self, scenario: str, seed: int, speed: float) -> dict[str, Any]:
        with self._lock:
            self._stop_locked()
            stop_event = threading.Event()
            self._stop_event = stop_event
            self.scenario = scenario
            self.seed = seed
            self.speed = speed
            self.run_id = f"{scenario}-{seed}"
            self.error = None

            def _runner() -> None:
                try:
                    replay_mod.run_replay(scenario, seed, speed, stop_event)
                except Exception as exc:  # pragma: no cover - defensive runtime capture
                    with self._lock:
                        self.error = str(exc)

            thread = threading.Thread(target=_runner, name=f"replay-{scenario}-{seed}", daemon=True)
            self._thread = thread
            thread.start()
            return self._status_locked()

    def stop(self) -> dict[str, Any]:
        with self._lock:
            self._stop_locked()
            return self._status_locked()

    def clear_error(self) -> None:
        with self._lock:
            self.error = None

    def status(self) -> dict[str, Any]:
        with self._lock:
            return self._status_locked()

    def _status_locked(self) -> dict[str, Any]:
        running = self._thread is not None and self._thread.is_alive()
        return {
            "running": running,
            "run_id": self.run_id,
            "scenario": self.scenario,
            "seed": self.seed,
            "speed": self.speed,
            "error": self.error,
        }


def load_eval_csv_if_empty(csv_path: Path | None = None) -> int:
    """Seed eval_results from results/eval_metrics.csv on startup when the table is empty."""
    target = csv_path or Path(os.environ.get("NETMON_EVAL_CSV") or str(DEFAULT_EVAL_CSV))
    if not target.is_file():
        return 0

    rows_to_insert: list[tuple[str, str, str, float | None]] = []
    with target.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            raw_val = (row.get("value") or "").strip()
            val = float(raw_val) if raw_val != "" else None
            rows_to_insert.append((row["method"], row["metric"], row["scope"], val))

    if not rows_to_insert:
        return 0

    with db_mod.connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM eval_results")
            count_row = cur.fetchone()
            if count_row and int(count_row[0]) > 0:
                return 0
            cur.executemany(
                """
                INSERT INTO eval_results (method, metric, scope, value)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (method, metric, scope) DO NOTHING
                """,
                rows_to_insert,
            )
        conn.commit()
    return len(rows_to_insert)


def create_app() -> FastAPI:
    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        try:
            inserted = load_eval_csv_if_empty()
            if inserted:
                logger.info("Loaded %d evaluation rows from CSV into eval_results", inserted)
        except Exception as exc:
            logger.warning("Skipping startup eval_results preload: %s", exc)
        yield

    app = FastAPI(title="netmon", version="0.1.0", lifespan=lifespan)
    replay = ReplayManager()
    app.state.replay = replay

    @app.get("/api/health")
    def api_health() -> dict[str, Any]:
        db_status = "ok"
        try:
            with db_mod.connect() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1")
                    cur.fetchone()
        except Exception:
            db_status = "unavailable"
        return {
            "status": "ok",
            "db": db_status,
            "replay": replay.status(),
        }

    @app.get("/api/runs")
    def api_runs() -> dict[str, Any]:
        with _connect_or_503() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT
                      r.run_id,
                      r.source,
                      r.seed,
                      r.replay_start,
                      r.started_at,
                      COALESCE(s.link_id, CASE WHEN r.source = 'live' THEN 'uplink-live' ELSE 'uplink-sim' END) AS link_id,
                      COALESCE(l.capacity_bps, CASE WHEN r.source = 'live' THEN 10000000.0 ELSE 100000000.0 END) AS capacity_bps,
                      COALESCE(l.interval_s, CASE WHEN r.source = 'live' THEN 15 ELSE 60 END) AS interval_s,
                      COALESCE(s.sample_count, 0) AS sample_count,
                      s.latest_time
                    FROM runs r
                    LEFT JOIN LATERAL (
                      SELECT
                        link_id,
                        COUNT(*) AS sample_count,
                        MAX(time) AS latest_time
                      FROM link_samples ls
                      WHERE ls.run_id = r.run_id
                      GROUP BY link_id
                      ORDER BY sample_count DESC
                      LIMIT 1
                    ) s ON true
                    LEFT JOIN links l
                      ON l.link_id = COALESCE(s.link_id, CASE WHEN r.source = 'live' THEN 'uplink-live' ELSE 'uplink-sim' END)
                    ORDER BY r.started_at DESC
                    """
                )
                rows = cur.fetchall()
        runs = [
            {
                "run_id": row[0],
                "source": row[1],
                "seed": row[2],
                "replay_start": _iso_utc(row[3]),
                "started_at": _iso_utc(row[4]),
                "link_id": row[5],
                "capacity_bps": float(row[6]),
                "interval_s": int(row[7]),
                "sample_count": int(row[8]),
                "latest_time": _iso_utc(row[9]),
            }
            for row in rows
        ]
        return {"runs": runs}

    @app.get("/api/series")
    def api_series(
        run_id: str = Query(...),
        link_id: str | None = Query(default=None),
        since: str | None = Query(default=None),
        include_history: bool = Query(default=False),
        limit: int = Query(default=2000, ge=1, le=20000),
    ) -> dict[str, Any]:
        since_dt = _parse_iso(since)
        with _connect_or_503() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT source, replay_start FROM runs WHERE run_id = %s",
                    (run_id,),
                )
                run_row = cur.fetchone()
                if run_row is None:
                    raise HTTPException(status_code=404, detail=f"Unknown run_id: {run_id}")
                source, replay_start = run_row

                resolved_link = link_id or ("uplink-live" if source == "live" else "uplink-sim")
                cur.execute(
                    "SELECT capacity_bps, interval_s FROM links WHERE link_id = %s",
                    (resolved_link,),
                )
                link_row = cur.fetchone()
                capacity_bps = float(link_row[0]) if link_row else (10_000_000.0 if source == "live" else 100_000_000.0)
                interval_s = int(link_row[1]) if link_row else (15 if source == "live" else 60)

                lower_bound = since_dt
                if lower_bound is None and not include_history and replay_start is not None:
                    lower_bound = replay_start

                if lower_bound is not None:
                    cur.execute(
                        """
                        SELECT time, util, bps
                        FROM link_samples
                        WHERE run_id = %s AND link_id = %s AND time >= %s
                        ORDER BY time ASC
                        LIMIT %s
                        """,
                        (run_id, resolved_link, lower_bound, limit),
                    )
                    sample_rows = cur.fetchall()
                else:
                    cur.execute(
                        """
                        SELECT time, util, bps FROM (
                          SELECT time, util, bps
                          FROM link_samples
                          WHERE run_id = %s AND link_id = %s
                          ORDER BY time DESC
                          LIMIT %s
                        ) sub
                        ORDER BY time ASC
                        """,
                        (run_id, resolved_link, limit),
                    )
                    sample_rows = cur.fetchall()

                samples = [
                    {
                        "time": _iso_utc(r[0]),
                        "util": float(r[1]),
                        "bps": float(r[2]),
                    }
                    for r in sample_rows
                ]

                cur.execute(
                    """
                    SELECT DISTINCT ON (method) method, made_at
                    FROM forecasts
                    WHERE run_id = %s AND link_id = %s
                    ORDER BY method, made_at DESC
                    """,
                    (run_id, resolved_link),
                )
                latest_forecasts = cur.fetchall()
                forecasts_out: dict[str, Any] = {}
                for method, made_at in latest_forecasts:
                    cur.execute(
                        """
                        SELECT horizon, target_time, util_pred, util_low, util_high
                        FROM forecasts
                        WHERE run_id = %s AND link_id = %s AND method = %s AND made_at = %s
                        ORDER BY horizon ASC
                        """,
                        (run_id, resolved_link, method, made_at),
                    )
                    pts = cur.fetchall()
                    points_out = []
                    for p in pts:
                        pred = float(p[2])
                        raw_low = _finite_float(p[3])
                        raw_high = _finite_float(p[4])
                        low = pred if raw_low is None else max(0.0, min(raw_low, pred))
                        high = pred if raw_high is None else min(1.0, max(raw_high, pred))
                        points_out.append(
                            {
                                "horizon": int(p[0]),
                                "target_time": _iso_utc(p[1]),
                                "util_pred": pred,
                                "util_low": round(low, 6),
                                "util_high": round(high, 6),
                            }
                        )
                    forecasts_out[method] = {
                        "made_at": _iso_utc(made_at),
                        "points": points_out,
                    }

                cur.execute(
                    """
                    SELECT kind, start_time, end_time
                    FROM labels
                    WHERE run_id = %s AND link_id = %s
                    ORDER BY start_time ASC
                    """,
                    (run_id, resolved_link),
                )
                labels = [
                    {
                        "kind": r[0],
                        "start_time": _iso_utc(r[1]),
                        "end_time": _iso_utc(r[2]),
                    }
                    for r in cur.fetchall()
                ]

        return {
            "run_id": run_id,
            "link_id": resolved_link,
            "source": source,
            "synthetic": source == "synthetic",
            "capacity_bps": capacity_bps,
            "interval_s": interval_s,
            "sat_threshold": SAT_THRESHOLD,
            "replay_start": _iso_utc(replay_start),
            "samples": samples,
            "forecasts": forecasts_out,
            "labels": labels,
        }

    @app.get("/api/alerts")
    def api_alerts(
        run_id: str = Query(...),
        link_id: str | None = Query(default=None),
    ) -> dict[str, Any]:
        with _connect_or_503() as conn:
            with conn.cursor() as cur:
                if link_id:
                    cur.execute(
                        """
                        SELECT run_id, link_id, method, kind, raised_at, cleared_at, eta, value, detail
                        FROM alerts
                        WHERE run_id = %s AND link_id = %s
                        ORDER BY raised_at ASC
                        """,
                        (run_id, link_id),
                    )
                else:
                    cur.execute(
                        """
                        SELECT run_id, link_id, method, kind, raised_at, cleared_at, eta, value, detail
                        FROM alerts
                        WHERE run_id = %s
                        ORDER BY raised_at ASC
                        """,
                        (run_id,),
                    )
                rows = cur.fetchall()

        alerts = [
            {
                "run_id": r[0],
                "link_id": r[1],
                "method": r[2],
                "kind": r[3],
                "raised_at": _iso_utc(r[4]),
                "cleared_at": _iso_utc(r[5]),
                "eta": _iso_utc(r[6]),
                "value": float(r[7]),
                "detail": r[8] if isinstance(r[8], dict) else {},
            }
            for r in rows
        ]
        by_method: dict[str, list[dict[str, Any]]] = {m: [] for m in METHODS_ORDER}
        for alert in alerts:
            by_method.setdefault(alert["method"], []).append(alert)
        return {
            "run_id": run_id,
            "alerts": alerts,
            "by_method": by_method,
        }

    @app.get("/api/talkers")
    def api_talkers(
        run_id: str = Query(...),
        minutes: int = Query(default=15, ge=1, le=1440),
        limit: int = Query(default=10, ge=1, le=100),
    ) -> dict[str, Any]:
        with _connect_or_503() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT COALESCE(
                      (SELECT MAX(time) FROM link_samples WHERE run_id = %s),
                      (SELECT MAX(time) FROM uplink_flows WHERE run_id = %s)
                    )
                    """,
                    (run_id, run_id),
                )
                as_of_row = cur.fetchone()
                as_of: datetime | None = as_of_row[0] if as_of_row else None
                if as_of is None:
                    return {
                        "run_id": run_id,
                        "window_minutes": minutes,
                        "as_of": None,
                        "talkers": [],
                    }
                window_start = as_of - timedelta(minutes=minutes)
                cur.execute(
                    """
                    SELECT
                      host(src_host) AS src_host,
                      host(dst_host) AS dst_host,
                      proto,
                      dst_port,
                      SUM(octets)::bigint AS octets,
                      SUM(packets)::bigint AS packets
                    FROM uplink_flows
                    WHERE run_id = %s AND time >= %s AND time <= %s
                    GROUP BY host(src_host), host(dst_host), proto, dst_port
                    ORDER BY octets DESC
                    LIMIT %s
                    """,
                    (run_id, window_start, as_of, limit),
                )
                rows = cur.fetchall()
                cur.execute(
                    """
                    SELECT COALESCE(SUM(octets), 0)::bigint
                    FROM uplink_flows
                    WHERE run_id = %s AND time >= %s AND time <= %s
                    """,
                    (run_id, window_start, as_of),
                )
                total_row = cur.fetchone()

        total_octets = int(total_row[0] or 0) if total_row else sum(int(r[4] or 0) for r in rows)
        talkers = [
            {
                "src_host": r[0],
                "dst_host": r[1],
                "proto": int(r[2]) if r[2] is not None else None,
                "dst_port": int(r[3]) if r[3] is not None else None,
                "octets": int(r[4] or 0),
                "packets": int(r[5] or 0),
                "share": round((int(r[4] or 0) / total_octets), 4) if total_octets > 0 else 0.0,
            }
            for r in rows
        ]
        return {
            "run_id": run_id,
            "window_minutes": minutes,
            "as_of": _iso_utc(as_of),
            "talkers": talkers,
        }

    @app.get("/api/params")
    def api_params() -> dict[str, Any]:
        params_path = str(REPO_ROOT / "config" / "params.yaml")
        return {
            "synthetic": asdict(load_params("synthetic", params_path)),
            "live": asdict(load_params("live", params_path)),
        }

    @app.get("/api/eval")
    def api_eval() -> dict[str, Any]:
        with _connect_or_503() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT method, metric, scope, value
                    FROM eval_results
                    ORDER BY scope ASC, metric ASC, method ASC
                    """
                )
                rows = cur.fetchall()
        return {
            "synthetic": True,
            "rows": [
                {
                    "method": r[0],
                    "metric": r[1],
                    "scope": r[2],
                    "value": _finite_float(r[3]),
                }
                for r in rows
            ],
        }

    @app.get("/api/replay/status")
    def api_replay_status() -> dict[str, Any]:
        return replay.status()

    @app.post("/api/replay/start")
    def api_replay_start(req: ReplayStartRequest | None = None) -> dict[str, Any]:
        body = req or ReplayStartRequest()
        return replay.start(body.scenario, body.seed, body.speed)

    @app.post("/api/replay/stop")
    def api_replay_stop() -> dict[str, Any]:
        return replay.stop()

    @app.post("/api/replay/reset")
    def api_replay_reset(req: ReplayResetRequest | None = None) -> dict[str, Any]:
        status = replay.stop()
        replay.clear_error()
        target_run = (req.run_id if req and req.run_id else None) or status["run_id"] or "demo-7"
        with _connect_or_503() as conn:
            with conn.cursor() as cur:
                for table in ("link_samples", "uplink_flows", "forecasts", "alerts", "labels", "runs"):
                    cur.execute(f"DELETE FROM {table} WHERE run_id = %s", (target_run,))
            conn.commit()
        return {
            "reset": True,
            "run_id": target_run,
            "running": False,
        }

    dist_dir = _resolve_dist_dir()
    if dist_dir is not None:
        assets_dir = dist_dir / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def spa_fallback(full_path: str) -> FileResponse:
            if full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="Not found")
            candidate = (dist_dir / full_path).resolve()
            if full_path and candidate.is_file() and candidate.is_relative_to(dist_dir.resolve()):
                return FileResponse(candidate)
            return FileResponse(dist_dir / "index.html")

    return app


app = create_app()
