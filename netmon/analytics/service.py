"""Online analyzer daemon polling TimescaleDB and writing forecasts/alerts."""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import MutableMapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from netmon.analytics.engine import Engine
from netmon.config import Params, load_params
from netmon.contracts import Sample
from netmon.db import connect, heartbeat

logger = logging.getLogger(__name__)

_LIST_RUN_LINKS_SQL = """
SELECT DISTINCT
  ls.run_id,
  ls.link_id,
  r.started_at,
  r.replay_start,
  COALESCE(l.source, r.source) AS source
FROM link_samples ls
JOIN runs r ON r.run_id = ls.run_id
LEFT JOIN links l ON l.link_id = ls.link_id
ORDER BY ls.run_id, ls.link_id
"""

_HISTORY_SQL = """
SELECT time, util
FROM link_samples
WHERE run_id = %s AND link_id = %s AND time < %s
ORDER BY time ASC
"""

_NEW_SINCE_SQL = """
SELECT time, util
FROM link_samples
WHERE run_id = %s AND link_id = %s AND time > %s
ORDER BY time ASC
"""

_NEW_FROM_SQL = """
SELECT time, util
FROM link_samples
WHERE run_id = %s AND link_id = %s AND time >= %s
ORDER BY time ASC
"""

_NEW_ALL_SQL = """
SELECT time, util
FROM link_samples
WHERE run_id = %s AND link_id = %s
ORDER BY time ASC
"""

_UPSERT_FORECAST_SQL = """
INSERT INTO forecasts (made_at, run_id, link_id, method, horizon, target_time, util_pred, util_low, util_high)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (run_id, link_id, method, horizon, made_at) DO UPDATE
SET target_time = EXCLUDED.target_time,
    util_pred = EXCLUDED.util_pred,
    util_low = EXCLUDED.util_low,
    util_high = EXCLUDED.util_high
"""

_UPSERT_ALERT_SQL = """
INSERT INTO alerts (run_id, link_id, method, kind, raised_at, cleared_at, eta, value, detail)
VALUES (%s, %s, %s, %s, %s, NULL, %s, %s, %s::jsonb)
ON CONFLICT (run_id, link_id, method, raised_at, kind) DO UPDATE
SET eta = EXCLUDED.eta, value = EXCLUDED.value, detail = EXCLUDED.detail
"""

_CLEAR_ALERT_SQL = """
UPDATE alerts
SET cleared_at = %s
WHERE run_id = %s AND link_id = %s AND method = %s AND raised_at = %s AND kind = %s
"""


@dataclass
class RunLinkState:
    started_at: datetime
    replay_start: datetime | None
    engine: Engine
    watermark: datetime | None = None


def run_once(
    conn: Any,
    state: MutableMapping[tuple[str, str], RunLinkState],
    params_by_source: dict[str, Params] | None = None,
) -> int:
    """Process all unseen samples for every active (run_id, link_id) pair."""
    processed = 0
    params_cache = dict(params_by_source) if params_by_source is not None else {}

    with conn.cursor() as cur:
        cur.execute(_LIST_RUN_LINKS_SQL)
        run_links = cur.fetchall()

        active_keys = {(row[0], row[1]) for row in run_links}
        for stale_key in [k for k in state if k not in active_keys]:
            del state[stale_key]

        for run_id, link_id, started_at, replay_start, source in run_links:
            if source not in params_cache:
                params_cache[source] = load_params(source)
            params = params_cache[source]

            key = (run_id, link_id)
            entry = state.get(key)
            if entry is None or entry.started_at != started_at:
                history: list[Sample] = []
                if replay_start is not None:
                    cur.execute(_HISTORY_SQL, (run_id, link_id, replay_start))
                    history = [
                        Sample(time=r[0], util=float(r[1]))
                        for r in cur.fetchall()
                    ]
                entry = RunLinkState(
                    started_at=started_at,
                    replay_start=replay_start,
                    engine=Engine(params, history),
                    watermark=None,
                )
                state[key] = entry

            if entry.watermark is not None:
                cur.execute(_NEW_SINCE_SQL, (run_id, link_id, entry.watermark))
            elif replay_start is not None:
                cur.execute(_NEW_FROM_SQL, (run_id, link_id, replay_start))
            else:
                cur.execute(_NEW_ALL_SQL, (run_id, link_id))

            sample_rows = cur.fetchall()
            for t, u in sample_rows:
                sample = Sample(time=t, util=float(u))
                out = entry.engine.update(sample)
                entry.watermark = t
                processed += 1

                for fc in out.forecasts:
                    cur.execute(
                        _UPSERT_FORECAST_SQL,
                        (
                            fc.made_at,
                            run_id,
                            link_id,
                            fc.method,
                            fc.horizon,
                            fc.target_time,
                            fc.util_pred,
                            fc.util_low,
                            fc.util_high,
                        ),
                    )
                for al in out.alerts:
                    if al.action == "raise":
                        cur.execute(
                            _UPSERT_ALERT_SQL,
                            (
                                run_id,
                                link_id,
                                al.method,
                                al.kind,
                                al.raised_at,
                                al.eta,
                                al.value,
                                json.dumps(al.detail),
                            ),
                        )
                    elif al.action == "clear":
                        cur.execute(
                            _CLEAR_ALERT_SQL,
                            (
                                al.time,
                                run_id,
                                link_id,
                                al.method,
                                al.raised_at,
                                al.kind,
                            ),
                        )

    conn.commit()
    return processed


def main(stop_event: threading.Event | None = None, poll_seconds: float = 1.0) -> None:
    """Run the analyzer loop every second and update the heartbeat file."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    state: dict[tuple[str, str], RunLinkState] = {}
    conn = None

    while stop_event is None or not stop_event.is_set():
        try:
            if conn is None or getattr(conn, "closed", False):
                conn = connect()
            run_once(conn, state)
        except Exception as exc:
            logger.exception("Analyzer cycle failed; will retry: %s", exc)
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
                conn = None

        heartbeat()
        if stop_event is not None:
            if stop_event.wait(poll_seconds):
                break
        else:
            time.sleep(poll_seconds)


if __name__ == "__main__":
    main()
