"""SNMPv2c counter poller for the live virtual node."""

from __future__ import annotations

import logging
import os
import signal
import subprocess
import time
from datetime import UTC, datetime

from netmon.db import connect, heartbeat

IFNAME_OID = "1.3.6.1.2.1.31.1.1.1.1"
IF_HC_OUT_OCTETS_OID = "1.3.6.1.2.1.31.1.1.1.10"
LINK_ID = "uplink-live"
RUN_ID = "live"

log = logging.getLogger(__name__)


def snmp_value(host: str, community: str, oid: str) -> str:
    """Read a single SNMPv2c scalar value using ``snmpget -v2c -Oqv``."""
    res = subprocess.run(
        ["snmpget", "-v2c", "-c", community, "-Oqv", host, oid],
        capture_output=True,
        text=True,
        check=True,
        timeout=5,
    )
    return res.stdout.strip().strip('"')


def find_ifindex(host: str, community: str, name: str = "eth0") -> int:
    """Resolve interface ``name`` to its SNMP ifIndex via ``ifName`` walk."""
    res = subprocess.run(
        ["snmpwalk", "-v2c", "-c", community, host, IFNAME_OID],
        capture_output=True,
        text=True,
        check=True,
        timeout=5,
    )
    for line in res.stdout.splitlines():
        line = line.strip()
        if "=" not in line:
            continue
        lhs, rhs = line.split("=", 1)
        val = rhs.strip()
        if ":" in val:
            _, val = val.split(":", 1)
        val = val.strip().strip('"')
        if val == name:
            idx_str = lhs.strip().rsplit(".", 1)[-1]
            return int(idx_str)
    raise LookupError(f"Interface {name!r} not found in SNMP walk of {host}")


def rate_bps(prev: tuple[float, int], cur: tuple[float, int]) -> float | None:
    """Compute bit/s from two ``(monotonic_s, octet_counter)`` readings."""
    t0, c0 = prev
    t1, c1 = cur
    dt = t1 - t0
    dc = c1 - c0
    if dt <= 0.0 or dc < 0:
        return None
    return (dc * 8.0) / dt


def _upsert_metadata(conn, capacity_bps: float, poll_seconds: int) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO links (link_id, name, capacity_bps, source, interval_s)
            VALUES (%s, %s, %s, 'live', %s)
            ON CONFLICT (link_id) DO UPDATE SET
              name = EXCLUDED.name,
              capacity_bps = EXCLUDED.capacity_bps,
              source = EXCLUDED.source,
              interval_s = EXCLUDED.interval_s
            """,
            (LINK_ID, "Live Virtual Node", capacity_bps, poll_seconds),
        )
        cur.execute(
            """
            INSERT INTO runs (run_id, source, seed, replay_start)
            VALUES (%s, 'live', NULL, NULL)
            ON CONFLICT (run_id) DO UPDATE SET
              source = EXCLUDED.source,
              seed = NULL,
              replay_start = NULL,
              started_at = now()
            """,
            (RUN_ID,),
        )
    conn.commit()


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    host = os.environ.get("VNODE_HOST", "vnode")
    community = os.environ["SNMP_COMMUNITY"]
    poll_seconds = int(os.environ.get("LIVE_POLL_SECONDS", "15"))
    capacity_bps = float(os.environ.get("LIVE_CAPACITY_BPS", "10000000"))

    running = True

    def _stop(_signum: int, _frame: object) -> None:
        nonlocal running
        running = False

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)

    heartbeat()

    conn = connect()
    _upsert_metadata(conn, capacity_bps, poll_seconds)

    ifindex: int | None = None
    while running and ifindex is None:
        heartbeat()
        try:
            ifindex = find_ifindex(host, community, "eth0")
            log.info("Resolved eth0 on %s to ifIndex %d", host, ifindex)
        except Exception as exc:
            log.warning("Waiting for SNMP on %s: %s", host, exc)
            time.sleep(2.0)

    if ifindex is None:
        conn.close()
        return 0

    oid = f"{IF_HC_OUT_OCTETS_OID}.{ifindex}"
    prev: tuple[float, int] | None = None
    next_poll = time.monotonic()

    try:
        while running:
            heartbeat()
            now_mono = time.monotonic()
            now_utc = datetime.now(UTC)
            try:
                raw_counter = snmp_value(host, community, oid)
                counter = int(raw_counter)
                cur = (now_mono, counter)
                if prev is not None:
                    bps = rate_bps(prev, cur)
                    if bps is not None:
                        util = max(0.0, min(1.0, bps / capacity_bps))
                        try:
                            with conn.cursor() as db_cur:
                                db_cur.execute(
                                    """
                                    INSERT INTO link_samples (time, run_id, link_id, bps, util)
                                    VALUES (%s, %s, %s, %s, %s)
                                    ON CONFLICT (run_id, link_id, time) DO NOTHING
                                    """,
                                    (now_utc, RUN_ID, LINK_ID, bps, util),
                                )
                            conn.commit()
                        except Exception as db_exc:
                            log.warning("DB write failed, reconnecting: %s", db_exc)
                            try:
                                conn.close()
                            except Exception:
                                pass
                            conn = connect()
                prev = cur
            except (subprocess.SubprocessError, ValueError, OSError) as exc:
                log.warning("SNMP poll failed for %s (%s): %s", host, oid, exc)

            heartbeat()
            next_poll += poll_seconds
            sleep_for = next_poll - time.monotonic()
            if sleep_for < 0:
                next_poll = time.monotonic()
                sleep_for = 0.0
            end_sleep = time.monotonic() + sleep_for
            while running and time.monotonic() < end_sleep:
                time.sleep(min(1.0, max(0.0, end_sleep - time.monotonic())))
    finally:
        try:
            conn.close()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
