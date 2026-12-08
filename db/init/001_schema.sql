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
