# Lab manual (outline)

Draft written before the build. Every command must be run and corrected on D5.

## Setup
Needs Linux, Docker with Compose, about 3 GB free RAM, internet for the first image pull.
1. Clone, `cp .env.example .env`, set the passwords and the SNMP community.
2. `docker compose up -d`, wait until `docker compose ps` shows healthy.
3. `docker compose --profile live up -d`.
4. Grafana at http://localhost:3000.

All replay data is generated. Do not point any tool here at a network you are not authorised to monitor.

## Exercises

| # | Title | Do | Answer |
|---|---|---|---|
| 1 | SNMP counters | From the poller container, `snmpget` `ifHCOutOctets` twice, 30 s apart | Compute bit rate and utilisation by hand; compare with the dashboard |
| 2 | Flow records | Run `loadgen`, query `uplink_flows` | Which host and port carry most bytes? What does SNMP show that flows do not, and the reverse? |
| 3 | Time-series queries | Use `time_bucket` on `link_samples` | Peak 5-minute utilisation; hour of day with the highest mean |
| 4 | Forecast and anomaly | Replay the demo scenario | Note raise times and predicted ETA per method; explain one false or missed alarm |
| 5 | Threshold trade-off | Evaluate thresholds 80% and 90% | Table of lead time against false alarms per day; which would you deploy and why |
| 6 | Break the model | Generate with `--noise-scale 2` and evaluate | How do the metrics change; what would real traffic do that the generator does not |

Viva questions: Why can no method warn long before a sudden step? Why tune and test on different seeds? Why
is a median-based slope used? What does clipping at link capacity do to forecast error?
