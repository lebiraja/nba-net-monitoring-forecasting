# Build split

Order: Phase 0 (lead) -> `mon-data`, `mon-analytics`, `mon-ui` in parallel (one worktree each) -> integration (lead).
Workers see only committed files: no `upstream/`, no `.env`. Everything they need is in `docs/`.

## Phase 0 (lead), complete before starting workers

| File | Content |
|---|---|
| `docker-compose.yml` | All services as `docs/docker.md`, including `web` on `127.0.0.1:8088` |
| `docker/app.Dockerfile` | `python:3.12-slim-bookworm`; apt `snmp`; `pip install -r requirements.txt`; `WORKDIR /app`; `COPY . .` |
| `docker/web.Dockerfile` | Multi-stage: `node:22-bookworm-slim` builds `web/` (`npm ci && npm run build`); `python:3.12-slim-bookworm` installs `requirements.txt`, copies repo and `/srv/web/dist`, runs `uvicorn netmon.web.app:app` |
| `docker/xenoeye.Dockerfile` | Two stages from commit `d16866097384047ee9784361e19975c610cb6cc7` + submodules; no `setcap`; `chown -R user:user /var/lib/xenoeye`; LICENSE at `/usr/share/doc/xenoeye/LICENSE` |
| `requirements.txt` | Pinned versions of `numpy`, `scipy`, `psycopg[binary]`, `PyYAML`, `pytest`, `fastapi`, `uvicorn`, `httpx` |
| `pyproject.toml` | pytest `pythonpath=["."]`, `testpaths=["tests"]` |
| `db/init/001_schema.sql` | Schema from `docs/API.md` |
| `netmon/__init__.py`, `netmon/contracts.py`, `netmon/config.py`, `netmon/db.py` | As `docs/API.md`, implemented |
| `netmon/{sim,analytics,live,web}/__init__.py` | Package markers |
| `netmon/sim/replay.py` | Stub `run_replay(scenario, seed, speed, stop_event)` |
| `netmon/web/app.py` | FastAPI app serving `web/dist` and `/api/*` endpoints from `docs/API.md` |
| `web/**` | React 18 + Vite + TypeScript + Tailwind + ECharts + lucide-react + `@fontsource-variable/{inter,jetbrains-mono}` + Vitest + `@testing-library/react` scaffold with `package-lock.json` |
| `config/params.yaml` | Values from `docs/API.md` (15 s live polling verified by Spike 2) |
| `fixtures/make_tiny.py`, `fixtures/tiny/{meta.json,samples.csv,labels.csv,flows.csv}` | 2 history days + 1 test day at 60 s, sine daily shape, tiny deterministic noise, one 60-minute ramp from 14:00 to 1.0 held 20 minutes |
| `tests/test_contracts.py`, `tests/test_web_skeleton.py` | `saturation_intervals`, params load, fixtures parse, `/api/health` and monkeypatched `/api/replay/{start,stop}` |
| `.gitignore`, `.dockerignore` | Ignore `data/`, `web/node_modules`, `web/dist` |
| `live/xenoeye/.gitkeep`, `live/vnode/.gitkeep`, `grafana/.gitkeep` | Placeholders |

Common constraints for all three workers: edit only inside your scope; do not change `netmon/contracts.py`,
`netmon/config.py`, `netmon/db.py`, `db/init/001_schema.sql`, `docker-compose.yml`, `requirements.txt`, or
`config/params.yaml` (report problems instead); no new Python dependencies; no secrets; run tests in Docker
(and run `npm` only inside Docker). First command in a worktree: `cp -n .env.example .env`. Set
`COMPOSE_PROJECT_NAME=netmon-<task>` so worktrees do not collide.

---

## Task `mon-data`: synthetic data, replayer, live path, and secondary Grafana view

- **id** `mon-data`  **tier** standard
- **Goal**: deterministic labelled synthetic datasets, a time-accelerated replay into the database, real SNMP and NetFlow from a virtual node into TimescaleDB, and one simple Grafana dashboard (lowest priority).
- **Context**:
  - Synthetic data must be obviously synthetic and reproducible: same arguments give byte-identical files.
  - Facts about xenoeye are in `docs/upstream-notes.md`. xenoeye inserts without column names, so `mo.conf` field order must match `uplink_flows`.
  - Phase 0 Spike 2 note: start `snmpd` with `-C -c /tmp/snmpd.conf` so it ignores `/etc/snmp/snmpd.conf` and does not fail binding `udp:161`. `15 s` SNMP counter polling is verified.
  - `netmon/web/app.py` calls `netmon.sim.replay.run_replay(scenario, seed, speed, stop_event)` in a thread: keep that exact signature working cleanly and check `stop_event.is_set()` (and `stop_event.wait(...)` instead of uninterruptible `time.sleep`) during streaming so `/api/replay/stop` responds promptly.
- **Read first**: `docs/architecture.md` (Traffic generator), `docs/API.md`, `docs/docker.md`, `docs/upstream-notes.md`, `docker-compose.yml`, `docker/xenoeye.Dockerfile`, `db/init/001_schema.sql`, `netmon/contracts.py`, `netmon/db.py`, `netmon/sim/replay.py`.
- **Scope**: `netmon/sim/**`, `netmon/live/**`, `live/**`, `docker/vnode.Dockerfile`, `grafana/**`, `tests/sim/**`, `tests/live/**`

Steps:
1. `netmon/sim/profile.py`: `diurnal(minute_of_day: np.ndarray) -> np.ndarray`,
   `base_demand(times, rng, noise_scale: float) -> np.ndarray`.
2. `netmon/sim/events.py`: `@dataclass(frozen=True) class Event(kind: str, start: int, duration: int, peak: float)`;
   `apply_event(demand: np.ndarray, ev: Event, rng) -> np.ndarray`;
   `schedule_eval(rng, days: int) -> list[Event]` (counts in `docs/architecture.md`, no overlaps, at least 90 samples between events); `schedule_demo() -> list[Event]`.
3. `netmon/sim/flows.py`: `make_flows(times, util, injected, capacity_bps, rng) -> list[dict]`, 4 background
   hosts plus `192.0.2.200` port 873 for injected load; `octets` per sample sums to `bps*interval/8` within 1%.
4. `netmon/sim/generate.py`: `generate(scenario: str, seed: int, noise_scale: float = 1.0) -> Dataset`
   (14 history days; test period 7 days for `eval`, 1 day for `demo`) and `write(dataset, out_dir)`. Labels:
   injected events plus `saturation` from `saturation_intervals`.
5. `netmon/sim/replay.py`: `reset_run(conn, run_id)` (delete the run from `link_samples`, `uplink_flows`, `forecasts`, `alerts`, `labels`, `runs`); `load_history(conn, ds)` in one transaction with the `links` and `runs` rows (`replay_start = meta.test_start`, link `uplink-sim`, run `<scenario>-<seed>`); `stream(conn, ds, speed: float, clock=time.monotonic, sleep=time.sleep, stop_event: threading.Event | None = None)` inserting each sample and its flows on schedule, and each label only once replay time reaches its start (schedule from the start time so delays do not accumulate); `run_replay(scenario: str, seed: int, speed: float, stop_event: threading.Event) -> None` tying `generate`, `connect`, `reset_run`, `load_history`, and `stream` together.
6. `netmon/sim/__main__.py`: `generate` and `replay` subcommands from `docs/API.md` (`--speed` defaults to `REPLAY_SPEED`).
7. `docker/vnode.Dockerfile`: `debian:bookworm-slim`; `snmpd snmp softflowd iperf3 iproute2 procps`.
8. `live/vnode/entrypoint.sh`: write `/tmp/snmpd.conf` (`rocommunity $SNMP_COMMUNITY`, `agentAddress udp:161`);
   `tc qdisc replace dev eth0 root tbf rate ${LIVE_CAPACITY_BPS}bit burst 32kbit latency 100ms`; start
   `snmpd -C -c /tmp/snmpd.conf`, `iperf3 -s -D`; run `softflowd -d -i eth0 -v 5 -n <xenoeye ip>:2055 -t maxlife=15 'not udp port 2055'`
   (resolve `xenoeye` with `getent`, retry until it resolves). Exit if any process dies. Check option spelling against `man softflowd` in the image.
9. `live/vnode/ramp.sh`: 12 steps of 30 s, `iperf3 -c vnode -u -R -b <k>M -t 30` for k = 1..11 then 11
   (scale by `LIVE_CAPACITY_BPS/10000000`); print each step with time.
10. `live/xenoeye/xenoeye.conf`: socket capture on `*:2055`, `devices`, `mo-dir /var/lib/xenoeye/mo`,
    `"db-export": "/opt/export.sh"`, templates db under `/var/lib/xenoeye/`. `devices.conf`: `[]` (if rejected, one entry with `sampling-rate` 1).
11. `live/xenoeye/mo/uplink/mo.conf`:
    `{"filter":"","fwm":[{"name":"flows","time":15,"fields":["octets desc","packets","src host","dst host","proto","dst port"]}]}`
12. `live/xenoeye/export.sh` (executable): collect `/var/lib/xenoeye/exp/*.sql`, run in one transaction with
    `PGPASSWORD="$POSTGRES_PASSWORD" psql -h timescaledb -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1`;
    delete on success; on failure move to `/var/lib/xenoeye/expfailed/` and print the psql error.
13. `netmon/live/poller.py`: `snmp_value(host, community, oid) -> str` (subprocess `snmpget -v2c -Oqv`),
    `find_ifindex(host, community, name="eth0") -> int` (`snmpwalk` of `1.3.6.1.2.1.31.1.1.1.1`),
    `rate_bps(prev: tuple[float,int], cur: tuple[float,int]) -> float | None` (None on counter decrease or zero time), `main()`: upsert `links` (`uplink-live`) and `runs` (`live`), every `LIVE_POLL_SECONDS` read `1.3.6.1.2.1.31.1.1.1.10.<ifindex>`, insert `link_samples`, heartbeat. SNMP timeouts are logged and skipped.
14. `grafana/` (lowest priority): `grafana/provisioning/datasources/netmon.yaml` (PostgreSQL, `url: timescaledb:5432`, credentials via `$POSTGRES_*`, `timescaledb: true`, uid `netmon`), `grafana/provisioning/dashboards/netmon.yaml` (path `/var/lib/grafana/dashboards`), and one simple secondary dashboard `grafana/dashboards/overview.json` (utilisation, alerts table, top talkers).
15. Tests:
    - `tests/sim/`: determinism; sample count and no gaps; util within `[0,1]`; each `ramp` and `step` produces a saturation interval; `benign_ramp` and `benign_burst` never do (check 20 seeds); history has no events; replay with a fake clock and fake connection keeps order, releases labels on time, and stops promptly on `stop_event`.
    - `tests/live/`: `rate_bps` cases, parsing with mocked subprocess, `mo.conf` field order equals the `uplink_flows` columns in `db/init/001_schema.sql`, Grafana dashboard JSON parses.

**Accept**:
```bash
docker compose build sim && docker compose run --rm --no-deps sim pytest tests/sim tests/live -q
docker compose run --rm --no-deps sim python -m netmon.sim generate --scenario demo --seed 7 --out data/demo
docker compose --profile live up -d --build timescaledb xenoeye vnode poller grafana
docker compose --profile live run --rm loadgen
docker compose exec timescaledb sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "select count(*), max(util) from link_samples where run_id='"'"'live'"'"'; select count(*) from uplink_flows;"'
# expected: both counts > 0, max(util) > 0.9
docker compose --profile live down -v
```

---

## Task `mon-analytics`: forecaster, anomaly detector, baselines, analyzer, evaluation

- **id** `mon-analytics`  **tier** heavy
- **Goal**: causal detectors, the online analyzer and the offline evaluation using the same classes.
- **Context**: correctness of the comparison is the point of the project. No look-ahead, no parameter fitted on
  the data being scored. Test against `fixtures/tiny/` and synthetic arrays in the tests; do not import
  `netmon.sim`.
- **Read first**: `docs/architecture.md` (Methods, Evaluation), `docs/API.md`, `netmon/contracts.py`,
  `netmon/config.py`, `config/params.yaml`.
- **Scope**: `netmon/analytics/**`, `tests/analytics/**`

Steps:
1. `profile.py`: `class DailyProfile` with `fit(history: Sequence[Sample]) -> DailyProfile`,
   `expected(t: datetime) -> float`, `mad(t: datetime) -> float`, `DailyProfile.empty()` (expected 0).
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
   `docs/architecture.md` exactly. Forecast error also for persistence and profile-only.
9. `evaluate.py`: CLI from `docs/API.md`; reads dataset directories, fits the profile on samples before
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

## Task `mon-ui`: FastAPI + React web dashboard

- **id** `mon-ui`  **tier** heavy
- **Goal**: complete the FastAPI JSON endpoints (`netmon/web/app.py`) and React + ECharts dashboard (`web/`) matching `docs/design.md` and `docs/API.md`, developed and verified against seeded fixture rows.
- **Context**: `mon-ui` runs in parallel with `mon-data` and `mon-analytics`. Develop and test the API and UI against seeded fixture rows (built from `fixtures/tiny/` plus sample `forecasts`, `alerts`, `eval_results`) and mocked `netmon.sim.replay.run_replay`. Run all `npm` commands inside Docker, never on the host.
- **Read first**: `docs/design.md`, `docs/API.md`, `db/init/001_schema.sql`, `netmon/web/app.py`, `web/package.json`, `fixtures/tiny/`.
- **Scope**: `web/**`, `netmon/web/**`, `tests/web/**`, `docs/screenshots/**`

Steps:
1. Complete/harden `netmon/web/app.py` to serve every endpoint in `docs/API.md` (`/api/health`, `/api/runs`, `/api/series`, `/api/alerts`, `/api/talkers`, `/api/eval`, `/api/replay/status`, `/api/replay/start`, `/api/replay/stop`, `/api/replay/reset`) and static SPA fallback.
2. Add a fixture-seeding helper in `tests/web/` (e.g. loading `fixtures/tiny/` plus synthetic `forecasts`, `alerts`, and `eval_results` rows) for local/Docker visual verification and integration tests.
3. Build the 4 screens in `web/src/` adhering strictly to `docs/design.md`:
   - **Replay** (default): large ECharts utilisation chart for the day, 95% threshold line, forecast line drawn forward from "now" with uncertainty band (`util_low`, `util_high`), alarm markers per method (readable by line style/shape as well as colour), large tabular-nums readout ("Link full in about N min" turning into actual lead time afterwards), play/stop/reset/speed controls, top talkers table below, clear "generated / replay" label.
   - **Live**: live utilisation chart (`run_id=live`), forecast + band, alerts, NetFlow top flows table.
   - **Evaluation**: baseline comparison charts + table from `/api/eval` (lead time, false alarms, forecast error), including where `forecast` loses (steps), with a one-line plain reading of each.
   - **How it works**: pipeline diagram and the method in four short steps.
4. Enforce `docs/design.md` visual rules: light theme, one deep teal/blue accent, 8px spacing grid, >= 13px text (15-16px body, 32-48px key numbers with `tabular-nums`), monospace addresses/ports/IDs, offline bundled `@fontsource-variable/*` fonts, accessible focus and keyboard nav, designed empty/loading/error/offline states, no layout jumps on polling refresh, no banned patterns.
5. Tests:
   - `tests/web/`: FastAPI `TestClient` tests covering all endpoints (mocking DB or using seeded test DB, and monkeypatching `netmon.sim.replay.run_replay`).
   - `web/src/**/*.test.tsx`: Vitest + `@testing-library/react` tests covering navigation, Replay readout/controls, Evaluation table/charts, and empty/error states.
6. Visual verification: run `timescaledb` + `web` seeded with fixture rows, screenshot each screen with headless Chromium in Docker (`mcr.microsoft.com/playwright`) at `1366x768` and `1920x1080`, inspect the images, fix any visual defects, repeat at least twice, and save final screenshots in `docs/screenshots/`.

**Accept**:
```bash
docker compose build web sim && docker compose run --rm --no-deps sim pytest tests/web -q
docker run --rm -v "$PWD/web:/src" node:22-bookworm-slim sh -c "cp -r /src /tmp/w && cd /tmp/w && npm ci && npm test && npm run build"
```

---

## Integration (lead)

1. Merge `mon-data`, `mon-analytics`, `mon-ui`; full `pytest` and web tests.
2. `docker compose down -v && docker compose up -d`; replay the demo scenario from the web UI (`http://127.0.0.1:8088`) and check Grafana (`http://127.0.0.1:3000`).
3. Live run three times; record the lead time of `forecast` against the 95% crossing in `STATUS.md`.
4. Generate seeds 0-9 into `data/tune/`, tune `params.yaml`, record changes in `DECISIONS.md`, commit.
5. Generate seeds 100-129 into `data/test/`, run `evaluate --to-db` once, commit `results/eval_report.md`.
6. Update docs, `STATUS.md`, `VERSIONS.md`; record the backup video.

`eval_results` is lost on `down -v`; rerun step 5's evaluate command (same data, same params) to refill it.
