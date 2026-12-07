# Architecture

Planned design. Not built yet.

```mermaid
flowchart LR
  subgraph live[Live path, real data from a virtual node]
    LG[loadgen<br/>iperf3 ramp] -->|UDP download| VN[vnode<br/>tbf 10 Mbit, snmpd, softflowd]
    VN -->|NetFlow v5 udp/2055| XE[xenoeye]
    PO[poller] -->|SNMP v2c| VN
  end
  subgraph replay[Replay path, generated data]
    SIM[sim: generator + replayer]
  end
  XE -->|SQL via psql| DB[(TimescaleDB)]
  PO --> DB
  SIM --> DB
  DB <--> AN[analyzer<br/>forecast, anomaly, thresholds]
  DB --> GF[Grafana]
  SIM -.dataset files.-> EV[evaluate] --> RP[results/eval_report.md]
```

## Components

| Component | Job |
|---|---|
| sim | Generate a deterministic dataset from a seed; replay it into the database at a speed factor |
| poller | Every `LIVE_POLL_SECONDS`, read `ifHCOutOctets` of vnode `eth0`, write utilisation |
| vnode | iperf3 server whose egress is shaped to 10 Mbit; snmpd; softflowd |
| xenoeye | Aggregate flows in 15 s windows, export to `uplink_flows` |
| analyzer | Per (run, link): feed new samples in time order to the detectors, write forecasts and alerts |
| evaluate | Run the same detector classes offline over dataset files, write metrics |
| Grafana | "Replay (generated data)" and "Live (virtual node)" dashboards |

## Data flow
1. Producers write `link_samples` (utilisation 0 to 1) and flows.
2. Analyzer polls once a second for samples newer than its watermark. Samples before `runs.replay_start` fit the
   daily profile; later ones are processed one at a time.
3. Alerts and forecasts are stored with data time, so lead time is read directly from the rows.
4. If `runs.started_at` changes (a replay was reset), the analyzer drops its state for that run and rebuilds.

## Traffic generator

Everything it produces is synthetic. Fixed dates (history from 2026-01-01, test period from 2026-01-15, UTC),
one sample per minute, capacity 100 Mbit/s.

`demand(t) = diurnal(t) * weekday_factor * (1 + AR1 noise) + injected(t)`, then
`util = min(demand, 0.985 + small noise)` (a full link cannot carry more).

- diurnal: about 0.10 at night, peaks near 0.55 late morning and afternoon (smooth curve).
- weekday_factor: 1.0 Monday to Friday, 0.5 weekend.
- AR1 noise: phi 0.9, stationary standard deviation 0.05 (times `noise_scale`).
- History: 14 days with no injections.
- Background flows per minute from a few hosts in documentation address ranges (192.0.2.0/24,
  198.51.100.0/24); injected load is attributed to one extra host so the dashboard can name it.

### Labelled events

| kind | Shape | Counts as saturation risk | Counts as anomaly |
|---|---|---|---|
| `ramp` | Linear extra load over 30-120 min until the link is full, held 10-30 min | yes | yes |
| `step` | Jump to full within 1-2 min, held 15-40 min | yes | yes |
| `offhours` | +0.25 to +0.40 between 00:00 and 05:00 | no | yes |
| `drop` | Traffic falls to under 20% of normal for 10-40 min in working hours | no | yes |
| `benign_ramp` | Ramp that peaks at 0.75-0.88 and recedes | no (trap) | neutral |
| `benign_burst` | 1-4 min burst to 0.80-0.97 | no (trap, unless 3 samples reach 0.95; keep under 3) | neutral |

Random evaluation scenario, 7 test days per seed: 4 `ramp`, 3 `benign_ramp`, 2 `step`, 6 `benign_burst`,
2 `offhours`, 2 `drop`, at non-overlapping random times.

Demo scenario (one test day, fixed times, seeded noise): `benign_burst` 09:30, `benign_ramp` 11:00 to 12:00
peaking 0.82, `ramp` from 14:00 saturating near 15:15, `drop` 20:00.

Saturation ground truth is computed from the final samples, not from the injection list: utilisation >= 0.95
for 3 or more consecutive samples; runs closer than 10 samples are merged.

## Methods

**Daily profile `s(t)`**: from history, median utilisation per minute of day, separately for weekdays and
weekends, smoothed with a 15-minute centred window; spread is the MAD of residuals per 30-minute bucket. With
no history (live path) `s(t) = 0` and no anomaly detection.

**`forecast` (ours)**: residual `r = util - s`. Over the last `window` residuals fit a Theil-Sen slope with a 90%
interval; use the slope only if the interval excludes zero. Level is the median of the last `level_window`
detrended residuals. `pred(h) = clip(s(t+h) + level + slope * sum(phi^k, k=1..h), 0, 1)`. Warning condition:
some `h <= horizon` has `pred(h) >= 0.95` and `util >= min_util`, or `util >= 0.95`. Raise after
`warn_confirm` consecutive samples, clear after `warn_clear` consecutive samples without it.

**`linear` (baseline)**: same warning logic, ordinary least-squares line over the same window, no profile, no
damping.

**`thr80_1`, `thr80_5`, `thr90_1`, `thr90_5` (baselines)**: utilisation >= T for N consecutive samples.

**`robust_z` (anomaly, ours)**: `z = r / max(1.4826 * MAD, mad_floor)`; raise `anomaly_high` or `anomaly_low`
after `anomaly_confirm` samples with `|z| > anomaly_z`; clear after `warn_clear` samples with `|z| < anomaly_z/2`.

## Evaluation

Protocol: tune on seeds 0-9, freeze `config/params.yaml`, then run seeds 100-129 once (210 test days). If
anything is changed after seeing test results, record it in DECISIONS.md and use new seeds (200-229).

Saturation warning, per method (`o` = onset index, `a` = alert raise index):
- An episode is a true positive if it is active at any point in `[o-120, end of saturation]` for some onset.
- Lead time per onset: `o - a` of the earliest such episode, capped at 120, 0 if raised at or after onset.
- Report: events detected, events warned before onset, median and 25th percentile lead (minutes), false
  episodes per day, false alarm minutes per day (alarm active with no saturation within the next 60 minutes and
  not currently saturated), precision. Split by event kind `ramp` and `step`.

Forecast error: mean absolute error in percentage points of capacity at 15, 30 and 60 minutes for ours,
persistence, profile only, and linear; all samples and, separately, samples inside `ramp` events.

Anomaly: share of `ramp`, `step`, `offhours`, `drop` events with an alert inside the event, detection delay,
false episodes per day, for `robust_z` and the thresholds. `benign_*` events are neither hits nor false alarms.

Expected but unproven: no method can warn long before a `step`; low thresholds will buy lead time with false
alarms. Report whatever is measured.

## Limits
Generated data with a regular daily shape favours a profile-based method. History is clean. One link,
independent of others. The live ramp is scripted.
