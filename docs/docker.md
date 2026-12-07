# Docker

`docker-compose.yml` service layout. Project name `netmon` (or `COMPOSE_PROJECT_NAME=netmon-<task>` per worktree). Services reach each other by service name.

| Service | Image / Build | Profile | Ports | mem_limit | Healthcheck |
|---|---|---|---|---|---|
| timescaledb | `timescale/timescaledb:2.17.2-pg16` | default | none | 768m | `pg_isready -U $POSTGRES_USER -d $POSTGRES_DB` |
| grafana | `grafana/grafana:11.4.0` | default | `127.0.0.1:3000:3000` | 384m | `wget -qO- localhost:3000/api/health` |
| analyzer | build `docker/app.Dockerfile` | default | none | 256m | heartbeat file younger than 30 s |
| web | build `docker/web.Dockerfile` | default | `127.0.0.1:8088:8088` | 384m | `GET http://127.0.0.1:8088/api/health` |
| sim | same app image (`netmon-app:latest`) | tools | none | 256m | none (one-shot) |
| xenoeye | build `docker/xenoeye.Dockerfile` | live | none | 384m | `grep -q ':0807 ' /proc/net/udp` (port 2055) |
| vnode | build `docker/vnode.Dockerfile` | live | none | 128m | `pgrep snmpd && pgrep softflowd && pgrep iperf3` |
| poller | app image (`netmon-app:latest`) | live | none | 128m | heartbeat file younger than 30 s |
| loadgen | vnode image (`netmon-vnode:latest`), `/opt/live/ramp.sh` | tools, live | none | 64m | none (one-shot) |

Memory limits total about 2.8 GB; expected use is lower.

Base images: `python:3.12-slim-bookworm`, `debian:bookworm-slim`, `gcc:bookworm`, `node:22-bookworm-slim`.
Verified in Phase 0:
- `docker/app.Dockerfile` (`sim`), `docker/web.Dockerfile` (`web` multi-stage Node build + FastAPI), and `docker/xenoeye.Dockerfile` (`xenoeye` from commit `d16866097384047ee9784361e19975c610cb6cc7`) build cleanly.
- `debian:bookworm-slim` packages `snmpd`, `snmp`, `iperf3`, `iproute2` install and `snmpd -C -c /tmp/snmpd.conf` updates `ifHCOutOctets` cleanly at a 15 s interval. (`softflowd` and `procps` remain for `mon-data`'s `docker/vnode.Dockerfile`.)

## Rules
- `env_file: .env` on services; set `BRAIN_API_KEY: ""` under `environment:` for every service so the key is not
  spread (no must-have service needs it).
- `depends_on` with `condition: service_healthy` for database consumers.
- `vnode` needs `cap_add: [NET_ADMIN, NET_RAW]`. xenoeye needs no extra capability (socket capture).
- Schema mounted as one file: `./db/init/001_schema.sql:/docker-entrypoint-initdb.d/100_schema.sql:ro`.
- Volume `dbdata` for the database. Grafana is fully provisioned from `./grafana/`, no volume.
- Grafana env: anonymous viewer on (port bound to localhost), `GF_DASHBOARDS_MIN_REFRESH_INTERVAL=1s`.
- App image copies the repo and also mounts it at `/app` in dev so tests see edits. `web` copies built static files to `/srv/web/dist` so the `/app` bind mount does not shadow the bundle.

## Commands
```bash
docker compose up -d
docker compose --profile live up -d
docker compose run --rm --no-deps sim pytest -q
docker compose down -v      # wipes the database, needed after schema edits
```
