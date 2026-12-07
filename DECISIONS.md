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
