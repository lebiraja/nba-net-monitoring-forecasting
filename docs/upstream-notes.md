# Upstream notes

From shallow clones on 2026-12-07. Read only; nothing was built or run.

## xenoeye
- Commit `d16866097384047ee9784361e19975c610cb6cc7` (2026-08-13). Licence ISC (`LICENSE`).
- Submodules (needed to build, empty in a plain clone): `tkvdb` `61efc7585596423376286c8bcf9157ef6ec3bf30`,
  `aajson` `7abedc584aa2382b29cf38b649698c756ebc75e0`.
- Build recipe: `Dockerfile` (autoreconf, configure with `--sysconfdir=/etc/xenoeye --localstatedir=/var/lib
  --libexecdir=/var/lib/xenoeye/scripts`, make install), runtime `debian:bookworm-slim` with `postgresql-client`,
  user `user` (uid 53842).
- Upstream's `Dockerfile` sets file capabilities and does not chown `/var/lib/xenoeye`. Ours: no `setcap` (socket
  capture only) and `chown -R user:user /var/lib/xenoeye`.
- Upstream `docker-compose.yml` uses `nerosketch/xenoeye` (third party). Fallback only. Index digest seen:
  `sha256:23227c1b2ac4c2ab6395995a9b1dff23e021da0b07b27c5c58199ea78d7c91f5` (first digest in
  `docker manifest inspect -v`; lead must re-check before pinning).

### Interfaces we depend on
| Fact | File |
|---|---|
| NetFlow v5, v9, IPFIX parsing; v5 is selected by header version | `netflow.c` (`netflow_process`) |
| Config: `capture`, `devices`, `mo-dir`, `export-dir`, `db-export`, `db-type` | `xenoeye.conf`, `xenoeye.c` |
| Monitoring object = `<mo-dir>/<name>/mo.conf`; `fwm` entries have `name`, `time`, `fields`, `limit`; empty `filter` matches all | `CONFIG.md`, `monit-objects.c` |
| Table name `<mo>_<fwm name>`; columns `time TIMESTAMPTZ` then fields in order; non-alphanumerics become `_` | `monit-objects-fwm.c` (`fwm_dump`), `filter-parser.c` |
| Export writes `create table if not exists`, `create index if not exists "<table>_idx"`, then `insert into "<table>" values` without column names | `monit-objects-fwm.c` |
| Row time is the collector's `time(NULL)` at dump, not the flow's time | `monit-objects-fwm.c` |
| The `db-export` script is `execl`-ed with no arguments and inherits the environment | `monit-objects-fwm.c` (`db_export`) |
| Reference export script (hard-coded credentials; we write our own) | `scripts/xe-dbexport-pg.sh` |

## LibreNMS
- Commit `aef00344a044c01b5f9556f52b44f5050bc036c7` (2026-12-05). Licence GPL-3.0 (`LICENSE.txt`).
- Metric exporters in `LibreNMS/Data/Store/`: Graphite, InfluxDB, InfluxDBv2, Kafka, OpenTSDB, Prometheus, RRD.
  None for PostgreSQL or TimescaleDB.
- Has a REST API for ports (`doc/API/Ports.md`) and 1-minute polling instructions
  (`doc/Support/1-Minute-Polling.md`).
- Not used (DECISIONS.md D1).

## Corrections to the proposal
- "Collects SNMP and flow data" cannot come from either tool alone as intended: xenoeye is flow only.
- LibreNMS does not fit the proposed TimescaleDB stack without an extra pipeline.
