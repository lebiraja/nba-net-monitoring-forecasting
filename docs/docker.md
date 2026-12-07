# Docker

Planned `docker-compose.yml`. Project name `netmon`. Services reach each other by service name.

| Service | Image | Profile | Ports | mem_limit | Healthcheck |
|---|---|---|---|---|---|
| timescaledb | `timescale/timescaledb:2.17.2-pg16` | default | none | 768m | `pg_isready -U $POSTGRES_USER -d $POSTGRES_DB` |
| grafana | `grafana/grafana:11.4.0` | default | `127.0.0.1:3000:3000` | 384m | `wget -qO- localhost:3000/api/health` |
| analyzer | build `docker/app.Dockerfile` | default | none | 256m | heartbeat file younger than 30 s |
| sim | same app image | tools | none | 256m | none (one-shot) |
| xenoeye | build `docker/xenoeye.Dockerfile` | live | none | 384m | `grep -q ':0807 ' /proc/net/udp` (port 2055) |
| vnode | build `docker/vnode.Dockerfile` | live | none | 128m | `pgrep snmpd && pgrep softflowd && pgrep iperf3` |
| poller | app image | live | none | 128m | heartbeat file |
| loadgen | vnode image, command `/opt/live/ramp.sh` | tools, live | none | 64m | none (one-shot) |

Memory limits total about 2.4 GB; expected use is lower. Not measured.

Base images: `python:3.12-slim-bookworm`, `debian:bookworm-slim`, `gcc:bookworm`. All image tags named here
were confirmed with `docker manifest inspect` on 2026-12-07. Debian packages (`snmp`, `snmpd`, `softflowd`,
`iperf3`, `iproute2`, `procps`) are unverified until the first build.

## Rules
- `env_file: .env` on services; set `BRAIN_API_KEY: ""` under `environment:` for every service so the key is not
  spread (no must-have service needs it).
- `depends_on` with `condition: service_healthy` for database consumers.
- `vnode` needs `cap_add: [NET_ADMIN, NET_RAW]`. xenoeye needs no extra capability (socket capture).
- Schema mounted as one file: `./db/init/001_schema.sql:/docker-entrypoint-initdb.d/100_schema.sql:ro`.
- Volume `dbdata` for the database. Grafana is fully provisioned from `./grafana/`, no volume.
- Grafana env: anonymous viewer on (port bound to localhost), `GF_DASHBOARDS_MIN_REFRESH_INTERVAL=1s`.
- App image copies the repo and also mounts it at `/app` in dev so tests see edits.

## Commands
```bash
docker compose up -d
docker compose --profile live up -d
docker compose run --rm --no-deps sim pytest
docker compose down -v      # wipes the database, needed after schema edits
```
