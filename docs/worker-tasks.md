# Build split

Order: Phase 0 (lead) -> A, B, C in parallel (agw, one worktree each) -> integration (lead).
Workers see only committed files: no `upstream/`, no `.env`. Everything they need is in `docs/`.

## Phase 0 (lead), commit before starting workers

| File | Content |
|---|---|
| `docker-compose.yml` | All services exactly as docs/docker.md, with mounts: `./:/app` (app services), `./grafana/provisioning:/etc/grafana/provisioning:ro`, `./grafana/dashboards:/var/lib/grafana/dashboards:ro`, `./live/xenoeye/xenoeye.conf` and `devices.conf` to `/etc/xenoeye/`, `./live/xenoeye/mo:/var/lib/xenoeye/mo:ro`, `./live/xenoeye/export.sh:/opt/export.sh:ro`, `./live/vnode:/opt/live:ro` |
| `docker/app.Dockerfile` | `python:3.12-slim-bookworm`; apt `snmp`; `pip install -r requirements.txt`; `WORKDIR /app`; `COPY . .` |
| `docker/xenoeye.Dockerfile` | Two stages as upstream's, but `git clone https://github.com/vmxdev/xenoeye && git checkout d16866097384047ee9784361e19975c610cb6cc7 && git submodule update --init`; add `git` in build stage; no `setcap`; `chown -R user:user /var/lib/xenoeye`; keep upstream LICENSE at `/usr/share/doc/xenoeye/LICENSE` |
| `requirements.txt` | numpy, scipy, psycopg[binary], PyYAML, pytest (pin the versions resolved at build) |
| `pyproject.toml` | pytest `pythonpath=["."]`, `testpaths=["tests"]` |
| `db/init/001_schema.sql` | Schema from docs/API.md |
| `netmon/__init__.py`, `netmon/contracts.py`, `netmon/config.py`, `netmon/db.py` | As docs/API.md, implemented |
| `netmon/{sim,analytics,live}/__init__.py` | Empty |
| `config/params.yaml` | Values from docs/API.md |
| `fixtures/make_tiny.py`, `fixtures/tiny/{meta.json,samples.csv,labels.csv,flows.csv}` | 2 history days + 1 test day at 60 s, sine daily shape, tiny deterministic noise, one 60-minute ramp from 14:00 to 1.0 held 20 minutes |
| `tests/test_contracts.py` | `saturation_intervals` (min length, merge gap), params load, fixtures parse |
| `.gitignore` | add `data/` |
| `.dockerignore` | `upstream`, `.env`, `.git`, `data` |
| `live/xenoeye/.gitkeep`, `live/vnode/.gitkeep`, `grafana/.gitkeep` | Placeholders |

Lead also:
1. Appends the missing DB, Grafana, SNMP and live variables to `.env` with `>>` without reading it.
2. Spike 1: `docker compose build xenoeye`. If it fails, switch to the fallback image in docs/upstream-notes.md.
3. Spike 2: throwaway Debian container with snmpd, generate traffic, `snmpget` `ifHCOutOctets` every 15 s. If
   values repeat, set the interval to 30 in `params.yaml` and `.env.example` before workers start.
4. `docker compose build sim && docker compose run --rm --no-deps sim pytest` passes.

Common constraints for A, B, C: edit only inside your scope; do not change `netmon/contracts.py`, `config.py`,
`db.py`, schema, compose or `config/params.yaml` (report problems instead); no new Python dependencies; no
secrets; run tests in Docker. First command in a worktree: `cp -n .env.example .env`. Set
`COMPOSE_PROJECT_NAME=netmon-<task>` so worktrees do not collide.

---

## Task A: traffic generator and replayer

- **id** `sim`  **tier** standard
- **Goal**: deterministic labelled synthetic datasets and a time-accelerated replay into the database.
- **Context**: the data must be obviously synthetic and reproducible: same arguments give byte-identical files.
- **Read first**: docs/architecture.md (Traffic generator), docs/API.md, `netmon/contracts.py`, `netmon/db.py`.
- **Scope**: `netmon/sim/**`, `tests/sim/**`

Steps:
1. `netmon/sim/profile.py`: `diurnal(minute_of_day: np.ndarray) -> np.ndarray`,
   `base_demand(times, rng, noise_scale: float) -> np.ndarray`.
2. `netmon/sim/events.py`: `@dataclass(frozen=True) class Event(kind: str, start: int, duration: int, peak: float)`;
   `apply_event(demand: np.ndarray, ev: Event, rng) -> np.ndarray`;
   `schedule_eval(rng, days: int) -> list[Event]` (counts in architecture.md, no overlaps, at least 90 samples
   between events); `schedule_demo() -> list[Event]`.
3. `netmon/sim/flows.py`: `make_flows(times, util, injected, capacity_bps, rng) -> list[dict]`, 4 background
   hosts plus `192.0.2.200` port 873 for injected load; `octets` per sample sums to `bps*interval/8` within 1%.
4. `netmon/sim/generate.py`: `generate(scenario: str, seed: int, noise_scale: float = 1.0) -> Dataset`
   (14 history days; test period 7 days for `eval`, 1 day for `demo`) and `write(dataset, out_dir)`. Labels:
   injected events plus `saturation` from `saturation_intervals`.
5. `netmon/sim/replay.py`: `reset_run(conn, run_id)` (delete the run from link_samples, uplink_flows, forecasts,
   alerts, labels, runs); `load_history(conn, ds)` in one transaction with the `links` and `runs` rows
   (`replay_start = meta.test_start`, link `uplink-sim`, run `<scenario>-<seed>`);
   `stream(conn, ds, speed: float, clock=time.monotonic, sleep=time.sleep)` inserting each sample and its
   flows on schedule, and each label only once replay time reaches its start. Schedule from the start time so
   delays do not accumulate.
6. `netmon/sim/__main__.py`: `generate` and `replay` subcommands from docs/API.md (`--speed` defaults to
   `REPLAY_SPEED`).
7. Tests: determinism; sample count and no gaps; util within [0,1]; each `ramp` and `step` produces a saturation
   interval; `benign_ramp` and `benign_burst` never do (check 20 seeds); history has no events; replay with a
   fake clock and fake connection keeps order and releases labels on time.

**Accept**:
```bash
docker compose build sim && docker compose run --rm --no-deps sim pytest tests/sim -q
docker compose run --rm --no-deps sim python -m netmon.sim generate --scenario demo --seed 7 --out data/demo
```

---

## Task B: forecaster, anomaly detector, baselines, analyzer, evaluation

- **id** `analytics`  **tier** heavy
- **Goal**: causal detectors, the online analyzer and the offline evaluation using the same classes.
- **Context**: correctness of the comparison is the point of the project. No look-ahead, no parameter fitted on
  the data being scored. Test against `fixtures/tiny/` and synthetic arrays in the tests; do not import
  `netmon.sim`.
- **Read first**: docs/architecture.md (Methods, Evaluation), docs/API.md, `netmon/contracts.py`,
  `netmon/config.py`, `config/params.yaml`.
- **Scope**: `netmon/analytics/**`, `tests/analytics/**`

Steps:
1. `profile.py`: `class DailyProfile` with `fit(history: Sequence[Sample]) -> DailyProfile`,
   `expected(t: datetime) -> float`, `mad(t) -> float`, `DailyProfile.empty()` (expected 0).
2. `episode.py`: `class Episode(confirm: int, clear: int)` with
   `step(condition: bool, clear_condition: bool | None = None) -> Literal["raise","clear"] | None`. All detectors
   use it.
3. `forecast.py`: `class TrendForecaster(params, profile)` (`method="forecast"`) and
   `class LinearForecaster(params)` (`method="linear"`), both `update(sample) -> Output`, emitting forecasts at
   `params.forecast_horizons` and `saturation_warning` alerts with `eta`. Window not yet full: no output. Use
   `scipy.stats.theilslopes(r, x, 0.90)`. A gap larger than 2 intervals clears the window.
4. `anomaly.py`: `class RobustZ(params, profile)` (`method="robust_z"`); silent if the profile is empty.
5. `baselines.py`: `class Threshold(level: float, n: int, params)`; methods `thr80_1`, `thr80_5`, `thr90_1`, `thr90_5`.
6. `engine.py`: `build_detectors(params, profile) -> list[Detector]`; `class Engine(params, history)` with
   `update(sample) -> Output`.
7. `service.py`: `run_once(conn, state) -> int` (for each run and link: fit on samples before `replay_start`,
   process newer ones in time order past the watermark, upsert `forecasts` and `alerts`, set `cleared_at`; rebuild
   when `runs.started_at` changes; params by `links.source`); `main()` loops every second and calls
   `heartbeat()`. A DB error is logged and retried, never fatal.
8. `metrics.py`: pure functions `score_saturation(alerts, sat_intervals, n_samples, kinds)`,
   `score_forecast(preds, truth, mask)`, `score_anomaly(alerts, labels)` implementing the definitions in
   architecture.md exactly. Forecast error also for persistence and profile-only.
9. `evaluate.py`: CLI from docs/API.md; reads dataset directories, fits the profile on samples before
   `test_start`, pools counts across seeds (do not average per-seed medians), writes `eval_report.md` (heading
   states "synthetic data", lists seeds and params) and `eval_metrics.csv`; `--to-db` upserts `eval_results`.
10. Tests: causality (outputs for a prefix equal outputs of the full series up to the cut); a clean ramp raises
    `forecast` before onset; flat noisy series raises nothing; step gives lead 0 or small; hand-computed cases
    for every metric; `run_once` with a fake connection is idempotent; evaluation runs on `fixtures/tiny`.

**Accept**:
```bash
docker compose build sim && docker compose run --rm --no-deps sim pytest tests/analytics -q
docker compose run --rm --no-deps sim python -m netmon.analytics.evaluate --data fixtures/tiny --out data/results-tiny
```

---

## Task C: live path and dashboards

- **id** `live`  **tier** standard
- **Goal**: real SNMP and NetFlow from a virtual node into the database, and two Grafana dashboards.
- **Context**: facts about xenoeye are in docs/upstream-notes.md. xenoeye inserts without column names, so
  `mo.conf` field order must match `uplink_flows`. The analyzer is built by another task: dashboards only read
  tables from docs/API.md; test them with hand-inserted rows.
- **Read first**: docs/architecture.md, docs/API.md, docs/docker.md, docs/upstream-notes.md, `docker-compose.yml`,
  `docker/xenoeye.Dockerfile`, `db/init/001_schema.sql`.
- **Scope**: `docker/vnode.Dockerfile`, `live/**`, `netmon/live/**`, `tests/live/**`, `grafana/**`

Steps:
1. `docker/vnode.Dockerfile`: `debian:bookworm-slim`; `snmpd snmp softflowd iperf3 iproute2 procps`.
2. `live/vnode/entrypoint.sh`: write `/tmp/snmpd.conf` (`rocommunity $SNMP_COMMUNITY`, `agentAddress udp:161`);
   `tc qdisc replace dev eth0 root tbf rate ${LIVE_CAPACITY_BPS}bit burst 32kbit latency 100ms`; start
   `snmpd`, `iperf3 -s -D`; run `softflowd -d -i eth0 -v 5 -n <xenoeye ip>:2055 -t maxlife=15 'not udp port 2055'`
   (resolve `xenoeye` with `getent`, retry until it resolves). Exit if any process dies. Check option spelling
   against `man softflowd` in the image.
3. `live/vnode/ramp.sh`: 12 steps of 30 s, `iperf3 -c vnode -u -R -b <k>M -t 30` for k = 1..11 then 11
   (scale by `LIVE_CAPACITY_BPS/10000000`); print each step with time.
4. `live/xenoeye/xenoeye.conf`: socket capture on `*:2055`, `devices`, `mo-dir /var/lib/xenoeye/mo`,
   `"db-export": "/opt/export.sh"`, templates db under `/var/lib/xenoeye/`. `devices.conf`: `[]` (if rejected,
   one entry with `sampling-rate` 1).
5. `live/xenoeye/mo/uplink/mo.conf`:
   `{"filter":"","fwm":[{"name":"flows","time":15,"fields":["octets desc","packets","src host","dst host","proto","dst port"]}]}`
6. `live/xenoeye/export.sh` (executable): collect `/var/lib/xenoeye/exp/*.sql`, run in one transaction with
   `PGPASSWORD="$POSTGRES_PASSWORD" psql -h timescaledb -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1`;
   delete on success; on failure move to `/var/lib/xenoeye/expfailed/` and print the psql error.
7. `netmon/live/poller.py`: `snmp_value(host, community, oid) -> str` (subprocess `snmpget -v2c -Oqv`),
   `find_ifindex(host, community, name="eth0") -> int` (`snmpwalk` of `1.3.6.1.2.1.31.1.1.1.1`),
   `rate_bps(prev: tuple[float,int], cur: tuple[float,int]) -> float | None` (None on counter decrease or zero
   time), `main()`: upsert `links` (`uplink-live`) and `runs` (`live`), every `LIVE_POLL_SECONDS` read
   `1.3.6.1.2.1.31.1.1.1.10.<ifindex>`, insert `link_samples`, heartbeat. SNMP timeouts are logged and skipped.
8. `grafana/provisioning/datasources/netmon.yaml` (PostgreSQL, `url: timescaledb:5432`, credentials via
   `$POSTGRES_*`, `timescaledb: true`, uid `netmon`) and `provisioning/dashboards/netmon.yaml`
   (path `/var/lib/grafana/dashboards`).
9. `grafana/dashboards/replay.json`, title "Replay (generated data)", UTC, absolute range
   2026-01-15 00:00-24:00, refresh 1s, variable `run` from `runs`: utilisation with 0.95 line and the 30-sample
   forecast plotted at `target_time`; annotations for `alerts` (colour per method) and `labels` kind
   `saturation`; table of alerts (method, kind, raised_at, eta); top source hosts; table from `eval_results`.
10. `grafana/dashboards/live.json`, title "Live (virtual node)", last 15 minutes, refresh 5s: utilisation,
    forecast, alerts table, top flows from `uplink_flows` where `run_id='live'`.
11. Tests `tests/live/`: `rate_bps` cases, parsing with mocked subprocess, `mo.conf` field order equals the
    `uplink_flows` columns in the schema file, dashboard JSON parses and titles state the data source.

**Accept**:
```bash
docker compose run --rm --no-deps sim pytest tests/live -q
docker compose --profile live up -d --build timescaledb xenoeye vnode poller grafana
docker compose --profile live run --rm loadgen
docker compose exec timescaledb sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "select count(*), max(util) from link_samples where run_id='"'"'live'"'"'; select count(*) from uplink_flows;"'
# expected: both counts > 0, max(util) > 0.9
docker compose --profile live down -v
```
Needs host port 3000 free; only this task starts services.

---

## Integration (lead)

1. Merge A, B, C; full `pytest`.
2. `docker compose down -v && docker compose up -d`; replay the demo scenario; check alert rows and the dashboard.
3. Live run three times; record the lead time of `forecast` against the 95% crossing in STATUS.md.
4. Generate seeds 0-9 into `data/tune/`, tune `params.yaml`, record changes in DECISIONS.md, commit.
5. Then generate seeds 100-129 into `data/test/`, run `evaluate --to-db` once, commit `results/eval_report.md`.
6. Update docs, STATUS, VERSIONS; record the backup video.

`eval_results` is lost on `down -v`; rerun step 5's evaluate command (same data, same params) to refill it.
