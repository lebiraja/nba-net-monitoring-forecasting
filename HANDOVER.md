# Handover

## Rules that bite
1. All replay and evaluation data is generated. Every dashboard title, report and slide must say so.
2. Never tune on seeds 100-129. Tune on 0-9, freeze `config/params.yaml`, run the test seeds once.
3. xenoeye inserts without a column list. `uplink_flows` columns must stay in the order of `mo.conf` fields;
   new columns go at the end with a default.
4. xenoeye stamps rows with its own wall clock, so replayed history cannot go through it. Replay writes to the
   database directly.
5. xenoeye's export runs `create index if not exists "uplink_flows_idx"`. Keep that index name.
6. Mount the schema as a single file into `/docker-entrypoint-initdb.d/`; mounting the folder hides
   TimescaleDB's own init scripts. Schema changes need `docker compose down -v`.
7. Detectors must be causal: output at time t uses only samples up to t. Online service and offline
   evaluation call the same classes.
8. Never read or print `.env`. Append missing variables with `>>`.
9. Public repo: no names, no college name, no secrets.
10. Do not run anything from `upstream/`.

## 2026-12-08 - Build merged
State: working. Quick start in README. Open: record the backup video, repeat the live run twice more, walk the
lab manual from a fresh clone, get faculty sign-off (BLOCKERS.md). The web bundle is one 1.3 MB chunk; harmless
locally. Anomaly detection is off on the live path (no history).

## 2026-12-07 - Planning done
State: documents only, nothing built. Start at docs/worker-tasks.md Phase 0. The two Phase 0 spikes (xenoeye
build, SNMP counter freshness) decide whether the live path needs a fallback.
