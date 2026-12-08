# Lab manual

## Setup
Needs Linux, Docker with Compose, about 3 GB free RAM, internet for the first image pull.
1. Clone, `cp .env.example .env`, set the passwords and the SNMP community.
2. `docker compose up -d --build --wait`
3. Web app at http://localhost:8088. Grafana at http://localhost:3000 (login from `.env`).
4. For the live path: `docker compose --profile live up -d --build --wait`, then
   `docker compose --profile live run --rm loadgen` (about 6 minutes).
5. Stop: `docker compose --profile live down` (add `-v` to erase all data).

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

## Commands

Exercise 1 (interface 2 is `eth0`; check with the first walk):

```bash
docker compose --profile live exec poller sh -c 'snmpwalk -v2c -c "$SNMP_COMMUNITY" -On vnode 1.3.6.1.2.1.31.1.1.1.1'
docker compose --profile live exec poller sh -c 'snmpget -v2c -c "$SNMP_COMMUNITY" -On vnode 1.3.6.1.2.1.31.1.1.1.10.2'
```

Exercises 2 and 3 (SQL prompt):

```bash
docker compose exec timescaledb sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

Exercises 5 and 6 (output goes to the gitignored `data/` folder; use `--noise-scale 1` for the baseline):

```bash
docker compose run --rm --no-deps sim sh -c 'python -m netmon.sim generate --scenario eval --seed 3 \
  --noise-scale 2 --out data/noise/eval-3 && python -m netmon.analytics.evaluate --data data/noise/eval-3 \
  --out data/noise/results && cat data/noise/results/eval_report.md'
```

Viva questions: Why can no method warn long before a sudden step? Why tune and test on different seeds? Why
is a median-based slope used? What does clipping at link capacity do to forecast error?
