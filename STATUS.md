# Status

## 2026-12-07 - Phase 0 complete
- Created core repository layout, Dockerfiles (`app`, `web`, `xenoeye`), `docker-compose.yml` (with `web` on `127.0.0.1:8088`), `db/init/001_schema.sql`, `config/params.yaml`, `netmon/{contracts,config,db}.py`, `netmon/sim/replay.py` stub, `netmon/web/app.py`, `fixtures/tiny/` (via `fixtures/make_tiny.py`), and `web/` React/Vite/TS/Tailwind/ECharts/Vitest scaffold with `web/package-lock.json`.
- Pinned Python dependencies in `requirements.txt` (`numpy==2.5.5`, `scipy==1.18.1`, `psycopg[binary]==3.3.9`, `PyYAML==6.0.4`, `pytest==9.2.0`, `fastapi==0.165.2`, `uvicorn==0.56.0`, `httpx==0.29.0`).
- Spike 1 (`docker compose build xenoeye`): succeeded from pinned commit `d16866097384047ee9784361e19975c610cb6cc7`; fallback image not needed.
- Spike 2 (SNMP counter freshness on `debian:bookworm-slim` with `iperf3` 1 Mbit/s): `ifHCOutOctets` updated at 15 s intervals (`0` -> `1841341` -> `3680716` -> `5520247`); kept `live.interval_s: 15` and `LIVE_POLL_SECONDS=15`. Discovered `snmpd` needs `-C -c /tmp/snmpd.conf` to avoid binding conflict with `/etc/snmp/snmpd.conf`.
- Verified `web` + `timescaledb` startup (`http://127.0.0.1:8088/api/health` returned `db: ok`, `http://127.0.0.1:8088/` served built SPA, all 8 schema tables created).
- Verified `web` Vitest (`1 passed`) and Vite production build inside `node:22-bookworm-slim`, and `pytest -q` (`7 passed`) inside `sim`.
- Updated `DECISIONS.md` (D6), `docs/API.md`, `docs/docker.md`, and `docs/worker-tasks.md` for the three disjoint worker tasks (`mon-data`, `mon-analytics`, `mon-ui`).
- Next: run `mon-data`, `mon-analytics`, and `mon-ui` in parallel worktrees.

## 2026-12-07 - Planning complete
- Cloned librenms (aef0034) and xenoeye (d168660) into `upstream/` for reference.
- Chose xenoeye for flows plus our own SNMP poller; LibreNMS not used (DECISIONS.md D1).
- Wrote plan, contracts, worker split and NBA documents.
