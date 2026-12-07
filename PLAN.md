# Plan

Written 2026-12-07. Visit date is not fixed but is within one week. Plan assumes six working days.

## Must-have

1. Replay of one generated day in Grafana, with a forecast warning shown before saturation.
2. Static threshold alerts on the same chart for comparison.
3. Evaluation report over unseen generated weeks: lead time, false alarms, forecast error.
4. Live path: virtual node, SNMP and NetFlow into TimescaleDB, visible in Grafana.
5. Anomaly flags (robust z-score against the daily profile).
6. NBA documents and a recorded backup of the demo.

## Stretch, only after all must-haves pass

In this order: Holt-Winters as another forecaster in the evaluation; second synthetic link on the dashboard;
noise-sensitivity table (`--noise-scale 1.5, 2`); plain-English alert explanation through the cloud LLM with a
labelled cache (contract in docs/API.md). LibreNMS is not a stretch goal.

## Schedule

| Day | Work | Acceptance criterion |
|---|---|---|
| D1 (Dec 8) | Phase 0 by lead (docs/worker-tasks.md), including two spikes | `docker compose up -d timescaledb grafana` healthy; `docker compose build xenoeye` succeeds; a hand-sent query shows SNMP counters changing at a 15 s interval on a test container; contract tests pass; committed |
| D2 (Dec 9) | Three parallel worker tasks A, B, C | Each task's accept commands pass in its worktree |
| D3 (Dec 10) | Merge, replay end to end | Demo scenario replays; rows in `link_samples`, `forecasts`, `alerts`; "Replay" dashboard shows the warning raised before the saturation onset |
| D4 (Dec 11) | Live path end to end; tune on seeds 0-9, freeze, evaluate on seeds 100-129 once | `uplink_flows` and live `link_samples` filling; live warning precedes 95% in 3 of 3 runs, or the failure is recorded; `results/eval_report.md` committed |
| D5 (Dec 12) | Dashboard cleanup, lab manual walked through from a fresh clone, docs corrected to match code, record backup video | Fresh clone to working demo by following the manual only; video under 5 minutes saved outside the repo or attached to a release |
| D6 (Dec 13) | Rehearse twice, buffer, faculty confirms CO/PO and names | Two clean rehearsals under 5 minutes |

If the visit is sooner: cut D6, then the live path from the spoken demo (keep a screenshot and the video).

## Demo script (5 minutes)

Before: `docker compose --profile live up -d`, dashboards "Replay", "Live" and the evaluation report open in
tabs, one terminal with both commands typed.

| Time | Action | Say |
|---|---|---|
| 0:00 | Start `loadgen` (live ramp, about 6 min) | "Thresholds tell you the link is full. We want to know before that." |
| 0:20 | Show architecture diagram | Two collectors, one database, our models |
| 0:45 | Start replay at 600x (a day in 2.4 min) | "This day is generated. We have no real history." |
| 1:00-3:00 | Replay dashboard: morning burst, mid-day ramp that stops short, afternoon ramp that saturates | Point at when each method raised an alarm, and at any false alarm of ours too |
| 3:00 | Evaluation table | Lead time and false alarms on weeks not used for tuning; where we lose (sudden steps) |
| 4:00 | Live dashboard | Real SNMP and NetFlow from a virtual node; warning and top talker |
| 4:40 | Close | Limits: generated data, one link, next step is real lab traffic |

The demo day is a fixed scenario chosen to show these cases. The evidence is the evaluation table, not that
one day. Say so if asked.

## Risks and fallbacks

| Risk | Fallback |
|---|---|
| xenoeye does not build from the pinned source | Use `nerosketch/xenoeye` (referenced by upstream's own compose file) pinned by digest, see docs/upstream-notes.md |
| net-snmp caches interface counters, so polls repeat values | Raise `LIVE_POLL_SECONDS` to 30 and lengthen the ramp; or read the counter twice and skip unchanged samples |
| `tc tbf` not allowed or kernel module missing | Drop the shaper, set capacity in the `links` row to the iperf3 peak rate |
| softflowd export timing makes flow panel lumpy | Accept; flows are for "who", SNMP is for "how much" |
| Forecaster does not beat straight-line extrapolation or an 80% threshold | Report it as measured. The project is the comparison; do not tune on test seeds |
| RAM pressure (about 6 GB free) | Memory limits in compose; run replay and live one at a time; stop other containers |
| Live demo fails on the day | Recorded video; replay needs no live containers |
