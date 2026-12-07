# Problem statement

## Problem
Network monitoring in teaching and small campus networks usually shows current traffic and raises an alarm
when a fixed limit is crossed. By then users already feel congestion, and short harmless bursts raise the same
alarm as a real build-up. Students see graphs but do not learn to predict or to measure how good an alarm is.

## Aim
Warn that a link is going to saturate before it does, and show by measurement when this is better than a fixed
threshold and when it is not.

## Objectives
1. Collect SNMP counters and NetFlow records from a virtual network node into a time-series database.
2. Generate labelled traffic with daily patterns and injected anomalies, clearly marked as generated.
3. Forecast link utilisation up to 60 minutes ahead and estimate time to saturation.
4. Detect behaviour that is unusual for the time of day.
5. Compare against static thresholds and straight-line extrapolation on lead time, false alarms and forecast
   error, on data not used for tuning.
6. Present it as a dashboard, a replayable demonstration and a set of lab exercises.

## Scope and limits
One link per run, virtual nodes only, no physical network equipment. Results on generated data show how the
methods behave on the patterns we modelled; they are not evidence about any real network.

## Outcomes
Working Docker setup, evaluation report, dashboards, lab manual.

## Team and dates
Faculty in charge: `<to be filled>`. Students: `<to be filled>`. Period: `<to be filled>`.
