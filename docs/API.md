# Contracts

The FastAPI service (`netmon/web/app.py`, port 8088) serves the built React SPA and the HTTP JSON API below. Grafana stays as a secondary view reading TimescaleDB directly.

## Database schema (`db/init/001_schema.sql`)

```sql
CREATE EXTENSION IF NOT EXISTS timescaledb;

CREATE TABLE links (
  link_id      text PRIMARY KEY,            -- 'uplink-sim', 'uplink-live'
  name         text NOT NULL,
  capacity_bps double precision NOT NULL,
  source       text NOT NULL CHECK (source IN ('synthetic','live')),
  interval_s   integer NOT NULL
);

CREATE TABLE runs (
  run_id       text PRIMARY KEY,            -- 'demo-7', 'live'
  source       text NOT NULL CHECK (source IN ('synthetic','live')),
  seed         integer,
  replay_start timestamptz,                 -- samples before this are history; NULL for live
  started_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE link_samples (
  time    timestamptz NOT NULL,
  run_id  text NOT NULL,
  link_id text NOT NULL,
  bps     double precision NOT NULL,
  util    double precision NOT NULL CHECK (util >= 0),
  PRIMARY KEY (run_id, link_id, time)
);
SELECT create_hypertable('link_samples','time');

-- Column order must equal the fields in live/xenoeye/mo/uplink/mo.conf
CREATE TABLE uplink_flows (
  time     timestamptz,
  octets   bigint,
  packets  bigint,
  src_host inet,
  dst_host inet,
  proto    bigint,
  dst_port bigint,
  run_id   text NOT NULL DEFAULT 'live'
);
SELECT create_hypertable('uplink_flows','time', create_default_indexes => false);
CREATE INDEX uplink_flows_idx ON uplink_flows (time);

CREATE TABLE forecasts (
  made_at     timestamptz NOT NULL,
  run_id      text NOT NULL,
  link_id     text NOT NULL,
  method      text NOT NULL,
  horizon     integer NOT NULL,             -- samples ahead
  target_time timestamptz NOT NULL,
  util_pred   double precision NOT NULL,
  util_low    double precision,
  util_high   double precision,
  PRIMARY KEY (run_id, link_id, method, horizon, made_at)
);
SELECT create_hypertable('forecasts','made_at');

CREATE TABLE alerts (
  run_id     text NOT NULL,
  link_id    text NOT NULL,
  method     text NOT NULL,                 -- forecast|linear|thr80_1|thr80_5|thr90_1|thr90_5|robust_z
  kind       text NOT NULL,                 -- saturation_warning|threshold|anomaly_high|anomaly_low
  raised_at  timestamptz NOT NULL,          -- data time, not wall time
  cleared_at timestamptz,
  eta        timestamptz,                   -- predicted saturation time
  value      double precision NOT NULL,     -- util when raised
  detail     jsonb NOT NULL DEFAULT '{}',
  PRIMARY KEY (run_id, link_id, method, raised_at, kind)
);

CREATE TABLE labels (
  run_id     text NOT NULL,
  link_id    text NOT NULL,
  kind       text NOT NULL,                 -- event kinds plus 'saturation'
  start_time timestamptz NOT NULL,
  end_time   timestamptz NOT NULL,
  PRIMARY KEY (run_id, link_id, kind, start_time)
);

CREATE TABLE eval_results (
  method text NOT NULL,
  metric text NOT NULL,
  scope  text NOT NULL,                     -- 'all'|'ramp'|'step'|'h15'|...
  value  double precision,
  PRIMARY KEY (method, metric, scope)
);
```

All writes are idempotent (`ON CONFLICT`); alert clear is an `UPDATE` of `cleared_at`.

## Python contracts (`netmon/contracts.py`, written in Phase 0, read-only for workers)

```python
EPOCH_HISTORY = datetime(2026, 1, 1, tzinfo=UTC)
EPOCH_TEST    = datetime(2026, 1, 15, tzinfo=UTC)
SAT_THRESHOLD = 0.95
SAT_MIN_SAMPLES = 3
SAT_MERGE_GAP = 10

@dataclass(frozen=True)
class Sample:      time: datetime; util: float
@dataclass(frozen=True)
class Forecast:    made_at: datetime; target_time: datetime; horizon: int; util_pred: float; method: str
@dataclass(frozen=True)
class AlertEvent:
    action: Literal["raise", "clear"]
    method: str
    kind: str
    time: datetime          # time of the sample that caused it
    raised_at: datetime     # same as time for "raise"; identifies the episode on "clear"
    value: float
    eta: datetime | None = None
    detail: dict = field(default_factory=dict)

@dataclass
class Output:      alerts: list[AlertEvent]; forecasts: list[Forecast]

class Detector(Protocol):
    method: str
    def update(self, sample: Sample) -> Output: ...

def saturation_intervals(utils: Sequence[float], threshold=SAT_THRESHOLD,
                         min_len=SAT_MIN_SAMPLES, merge_gap=SAT_MERGE_GAP) -> list[tuple[int, int]]:
    """Half-open index ranges [start, end) of saturation."""
```

`saturation_intervals` is implemented in Phase 0.

`netmon/config.py`:
```python
@dataclass(frozen=True)
class Params:
    interval_s: int; window: int; horizon: int; level_window: int; phi: float
    warn_confirm: int; warn_clear: int; min_util: float
    anomaly_z: float; anomaly_confirm: int; mad_floor: float
    forecast_horizons: tuple[int, ...]       # horizons stored in `forecasts`
def load_params(source: str, path: str = "config/params.yaml") -> Params: ...
def db_dsn() -> str:   # from POSTGRES_USER/PASSWORD/DB, host PGHOST or 'timescaledb'
```

`config/params.yaml` initial values:
```yaml
synthetic: {interval_s: 60, window: 30, horizon: 60, level_window: 5, phi: 0.99, warn_confirm: 3,
            warn_clear: 10, min_util: 0.5, anomaly_z: 4.0, anomaly_confirm: 3, mad_floor: 0.03,
            forecast_horizons: [15, 30, 60]}
live:      {interval_s: 15, window: 8, horizon: 16, level_window: 3, phi: 0.99, warn_confirm: 2,
            warn_clear: 4, min_util: 0.4, anomaly_z: 4.0, anomaly_confirm: 3, mad_floor: 0.05,
            forecast_horizons: [4, 8, 16]}
```

`netmon/db.py`: `connect() -> psycopg.Connection`, `heartbeat(path="/tmp/heartbeat") -> None`.

`netmon/sim/replay.py`:
```python
def run_replay(scenario: str, seed: int, speed: float, stop_event: threading.Event) -> None:
    """Reset the run, load history, and stream test samples/flows/labels until done or stop_event is set."""
```
Called in a background daemon thread by `POST /api/replay/start` (tests monkeypatch `netmon.sim.replay.run_replay`).

## HTTP API (`netmon/web/app.py`)

All timestamps are ISO 8601 UTC strings (`YYYY-MM-DDTHH:MM:SSZ`).

### `GET /api/health`
```json
{
  "status": "ok",
  "db": "ok",
  "replay": {
    "running": false,
    "run_id": null,
    "scenario": null,
    "seed": null,
    "speed": null,
    "error": null
  }
}
```
`db` is `"ok"` or `"unavailable"`. Always returns HTTP 200 for container healthchecks.

### `GET /api/runs`
Lists runs ordered by `started_at DESC`.
```json
{
  "runs": [
    {
      "run_id": "demo-7",
      "source": "synthetic",
      "seed": 7,
      "replay_start": "2026-01-15T00:00:00Z",
      "started_at": "2026-01-15T00:00:00Z",
      "link_id": "uplink-sim",
      "capacity_bps": 100000000.0,
      "interval_s": 60,
      "sample_count": 1440,
      "latest_time": "2026-01-15T23:59:00Z"
    }
  ]
}
```

### `GET /api/series`
Query parameters: `run_id` (required), `link_id` (optional; defaults to `uplink-live` for `live` or `uplink-sim` for `synthetic`), `since` (optional ISO 8601 UTC), `include_history` (bool, default `false`; when `false` and `since` is omitted, synthetic runs start at `replay_start`), `limit` (int, default `2000`, max `20000`).

Returns samples, latest forecast curve per method with uncertainty band (`util_low`, `util_high`), and ground-truth labels. Returns HTTP 404 if `run_id` does not exist.
```json
{
  "run_id": "demo-7",
  "link_id": "uplink-sim",
  "source": "synthetic",
  "synthetic": true,
  "capacity_bps": 100000000.0,
  "interval_s": 60,
  "sat_threshold": 0.95,
  "replay_start": "2026-01-15T00:00:00Z",
  "samples": [
    {
      "time": "2026-01-15T14:00:00Z",
      "util": 0.421,
      "bps": 42100000.0
    }
  ],
  "forecasts": {
    "forecast": {
      "made_at": "2026-01-15T14:30:00Z",
      "points": [
        {
          "horizon": 15,
          "target_time": "2026-01-15T14:45:00Z",
          "util_pred": 0.72,
          "util_low": 0.66,
          "util_high": 0.78
        }
      ]
    }
  },
  "labels": [
    {
      "kind": "ramp",
      "start_time": "2026-01-15T14:00:00Z",
      "end_time": "2026-01-15T15:20:00Z"
    }
  ]
}
```

### `GET /api/alerts`
Query parameters: `run_id` (required), `link_id` (optional).
```json
{
  "run_id": "demo-7",
  "alerts": [
    {
      "run_id": "demo-7",
      "link_id": "uplink-sim",
      "method": "forecast",
      "kind": "saturation_warning",
      "raised_at": "2026-01-15T14:42:00Z",
      "cleared_at": null,
      "eta": "2026-01-15T15:14:00Z",
      "value": 0.68,
      "detail": {}
    }
  ],
  "by_method": {
    "forecast": [],
    "linear": [],
    "thr80_1": [],
    "thr80_5": [],
    "thr90_1": [],
    "thr90_5": [],
    "robust_z": []
  }
}
```

### `GET /api/talkers`
Query parameters: `run_id` (required), `minutes` (int, default `15`), `limit` (int, default `10`). Aggregates `uplink_flows` over `[as_of - minutes, as_of]` where `as_of` is the latest sample or flow timestamp for `run_id`.
```json
{
  "run_id": "demo-7",
  "window_minutes": 15,
  "as_of": "2026-01-15T14:50:00Z",
  "talkers": [
    {
      "src_host": "192.0.2.200",
      "dst_host": "198.51.100.200",
      "proto": 6,
      "dst_port": 873,
      "octets": 450000000,
      "packets": 375000,
      "share": 0.642
    }
  ]
}
```

### `GET /api/params`
Returns the frozen detector parameters from `config/params.yaml`, keyed by source (`synthetic`, `live`).

### `GET /api/eval`
Returns rows from `eval_results`.
```json
{
  "synthetic": true,
  "rows": [
    {
      "method": "forecast",
      "metric": "median_lead_min",
      "scope": "ramp",
      "value": 24.0
    }
  ]
}
```

### Replay control
- `GET /api/replay/status` -> returns the `replay` object shown in `/api/health`.
- `POST /api/replay/start` -> body `{"scenario": "demo", "seed": 7, "speed": 600.0}` (all optional; `scenario` is `"demo"` or `"eval"`, `speed` defaults to `REPLAY_SPEED`). Stops any running replay thread, then spawns a daemon thread calling `netmon.sim.replay.run_replay(scenario, seed, speed, stop_event)`. Returns the updated replay status JSON.
- `POST /api/replay/stop` -> sets `stop_event` and joins briefly; returns the updated replay status JSON (`"running": false`).
- `POST /api/replay/reset` -> optional body `{"run_id": "demo-7"}` (defaults to active/last `run_id` or `"demo-7"`). Stops any active replay, deletes `run_id` from `link_samples`, `uplink_flows`, `forecasts`, `alerts`, `labels`, `runs`, and returns:
```json
{
  "reset": true,
  "run_id": "demo-7",
  "running": false
}
```

## Dataset directory (generator output, evaluator input)

```
<dir>/meta.json    {"run_id","seed","scenario","link_id","interval_s","capacity_bps","test_start","synthetic":true}
<dir>/samples.csv  time,util,bps                         (ISO 8601 UTC, history then test, no gaps)
<dir>/labels.csv   kind,start_time,end_time              (injected events plus computed 'saturation'; end exclusive)
<dir>/flows.csv    time,octets,packets,src_host,dst_host,proto,dst_port
```
`fixtures/tiny/` (Phase 0): 2 history days and 1 test day in this format with one hand-made `ramp`, built by a
committed script `fixtures/make_tiny.py` using only the standard library.

## Command line

| Command | Effect |
|---|---|
| `python -m netmon.sim generate --scenario demo\|eval --seed N --out DIR [--noise-scale 1.0]` | Write a dataset |
| `python -m netmon.sim replay --scenario demo --seed 7 [--speed 600]` | Reset the run, load history, stream the test period. `speed` = data seconds per wall second |
| `python -m netmon.analytics.service` | Online analyzer loop |
| `python -m netmon.analytics.evaluate --data DIR... --out results/ [--to-db]` | Writes `eval_report.md`, `eval_metrics.csv`; `--to-db` fills `eval_results` |
| `python -m netmon.live.poller` | SNMP poll loop |

## Environment variables

| Name | Used by | Default |
|---|---|---|
| POSTGRES_USER, POSTGRES_PASSWORD, POSTGRES_DB | database, app, xenoeye export, Grafana datasource | none, required |
| GF_SECURITY_ADMIN_USER, GF_SECURITY_ADMIN_PASSWORD | Grafana | none, required |
| SNMP_COMMUNITY | vnode, poller | none, required |
| LIVE_POLL_SECONDS | poller (must equal `live.interval_s`) | 15 |
| LIVE_CAPACITY_BPS | vnode shaper, poller | 10000000 |
| REPLAY_SPEED | sim | 600 |
| BRAIN_PROVIDER, BRAIN_BASE_URL, BRAIN_API_KEY, BRAIN_MODEL, BRAIN_FALLBACK_MODEL, GEMINI_PROJECT_NAME, GEMINI_PROJECT_NUMBER | stretch only | see `.env.example` |

## Stretch contract: alert explanation
`netmon/explain.py: explain(alert: dict, top_flows: list[dict]) -> tuple[str, str]` returning text and origin
(`live`, `fallback-model`, `cached`). Timeout 10 s, one retry on `BRAIN_MODEL`, then `BRAIN_FALLBACK_MODEL`,
then `fixtures/explain_cache.json`. Cached text is shown with the word "cached". Lead only; handles the key.
