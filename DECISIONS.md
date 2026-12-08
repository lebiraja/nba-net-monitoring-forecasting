# Decisions (append-only)

## D1 - 2026-12-07 - Collection: xenoeye for flows, own poller for SNMP, no LibreNMS
The proposal allows "LibreNMS or xenoeye". LibreNMS keeps its data in MariaDB and RRD files and has no
TimescaleDB export (`LibreNMS/Data/Store/` has Graphite, InfluxDB, Kafka, OpenTSDB, Prometheus, RRD), needs
several containers, and polls every 5 minutes unless reconfigured. xenoeye is a single small process that
writes SQL to PostgreSQL. xenoeye does not do SNMP, so a short poller of ours reads IF-MIB counters.
RAM comparison is an estimate, not measured.

## D2 - 2026-12-07 - Replay bypasses the collectors
Collectors timestamp on arrival. The replayer writes generated samples with simulated timestamps straight into
the same tables. The live path is what proves collection works.

## D3 - 2026-12-07 - Simple forecaster: daily profile plus robust damped trend
numpy and scipy only. No Prophet or deep model: short generated series, one week, and the model must be
explainable in a viva.

## D4 - 2026-12-07 - No HTTP API and no LLM in must-have scope
Grafana reads the database; control is by CLI. An LLM alert explanation is stretch.

## D5 - 2026-12-07 - Build xenoeye from a pinned commit
There is no image published by the xenoeye author that we could identify. Upstream's compose file points at
`nerosketch/xenoeye`, kept as fallback.

## D6 - 2026-12-07 - Custom FastAPI + React web dashboard as primary UI (overrides D4)
Grafana alone cannot cleanly show our custom forecast uncertainty band, interactive replay controls (start with
speed, stop, reset), and plain-English "Link full in about N min" / evaluation comparison story. We added a
FastAPI + React + TypeScript + Tailwind + ECharts web app (`netmon/web/app.py`, `web/`, port 8088) built in a
multi-stage Dockerfile (`docker/web.Dockerfile`) with offline bundled `@fontsource-variable/*` fonts. This
overrides the "No HTTP API" part of D4; Grafana stays as a secondary database-backed view and LLM alert
explanations remain stretch.

## D7 - 2026-12-07 - Tune synthetic forecast parameters on seeds 0-9 only
Evaluated candidate parameter sets exclusively on `data/tune/` (seeds 0-9, 70 test days, 40 ramps, 20 steps)
while keeping `data/test/` (seeds 100-129) completely untouched. With the Phase 0 defaults (`phi: 0.99`,
`min_util: 0.50`, `warn_clear: 10`), `forecast` achieved 34.5 min ramp median lead but suffered 0.57 false
episodes/day (23.86 false alarm min/day) and 8.88 pp 60-min MAE (worse than persistence 8.46 pp) because
near-undamped slopes extrapolated normal noise and benign ramps peaking at 0.75-0.88. Updating `synthetic`
in `config/params.yaml` to `phi: 0.97`, `min_util: 0.72`, `warn_clear: 5` (keeping `window: 30`,
`horizon: 60`, `level_window: 5`, `warn_confirm: 3`, and `robust_z` unchanged at `anomaly_z: 4.0`, which
already achieved 100/100 anomaly detection and 0.00 false episodes/day) improved tuning performance to:
40/40 ramps warned before onset (median 20.0 min, P25 12.8 min — ahead of all threshold baselines),
0.40 false episodes/day, 8.9 false alarm min/day (-63%, lower than `thr80_5` and `thr90_1`), 0.69 precision,
and `[3.91, 5.95, 8.05]` pp MAE across h15/h30/h60 (beating `linear` at all horizons and `persistence` at
h60). Parameters frozen before generating seeds 100-129.

## D8 - 2026-12-08 - Publish the test result as measured
On seeds 100-129 the straight-line baseline warns earlier than our forecaster on ramps (22 vs 18 min median) and
has lower error inside ramps, which tuning on seeds 0-9 did not predict. Parameters stay frozen; no re-tuning on
test seeds. The project is presented as a comparison, not as a winning method.
