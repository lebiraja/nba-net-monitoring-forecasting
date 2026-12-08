# Evaluation Report (Synthetic Data)

Evaluated on 30 synthetic dataset(s): run_ids=['eval-100', 'eval-101', 'eval-102', 'eval-103', 'eval-104', 'eval-105', 'eval-106', 'eval-107', 'eval-108', 'eval-109', 'eval-110', 'eval-111', 'eval-112', 'eval-113', 'eval-114', 'eval-115', 'eval-116', 'eval-117', 'eval-118', 'eval-119', 'eval-120', 'eval-121', 'eval-122', 'eval-123', 'eval-124', 'eval-125', 'eval-126', 'eval-127', 'eval-128', 'eval-129'], seeds=[100, 101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125, 126, 127, 128, 129].

## Frozen Parameters (`synthetic`)

```json
{
  "interval_s": 60,
  "window": 30,
  "horizon": 60,
  "level_window": 5,
  "phi": 0.97,
  "warn_confirm": 3,
  "warn_clear": 5,
  "min_util": 0.72,
  "anomaly_z": 4.0,
  "anomaly_confirm": 3,
  "mad_floor": 0.03,
  "forecast_horizons": [
    15,
    30,
    60
  ]
}
```

## Saturation Warning

| Method | Scope | Detected / Total | Warned Before Onset | Median Lead (min) | P25 Lead (min) | False Ep/Day | False Min/Day | Precision |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| forecast | all | 180/180 | 120 | 15.0 | 0.0 | 0.41 | 8.89 | 0.68 |
| forecast | ramp | 120/120 | 120 | 18.0 | 15.0 | - | - | - |
| forecast | step | 60/60 | 0 | 0.0 | 0.0 | - | - | - |
| linear | all | 180/180 | 120 | 17.0 | 0.0 | 0.44 | 9.61 | 0.66 |
| linear | ramp | 120/120 | 120 | 22.0 | 17.0 | - | - | - |
| linear | step | 60/60 | 0 | 0.0 | 0.0 | - | - | - |
| thr80_1 | all | 180/180 | 125 | 13.0 | 0.0 | 1.10 | 10.57 | 0.44 |
| thr80_1 | ramp | 120/120 | 120 | 16.0 | 12.8 | - | - | - |
| thr80_1 | step | 60/60 | 5 | 0.0 | 0.0 | - | - | - |
| thr80_5 | all | 180/180 | 120 | 8.5 | 0.0 | 0.12 | 4.44 | 0.87 |
| thr80_5 | ramp | 120/120 | 120 | 12.0 | 8.8 | - | - | - |
| thr80_5 | step | 60/60 | 0 | 0.0 | 0.0 | - | - | - |
| thr90_1 | all | 180/180 | 122 | 4.0 | 0.0 | 0.35 | 5.40 | 0.71 |
| thr90_1 | ramp | 120/120 | 120 | 5.0 | 4.0 | - | - | - |
| thr90_1 | step | 60/60 | 2 | 0.0 | 0.0 | - | - | - |
| thr90_5 | all | 180/180 | 78 | 0.0 | 0.0 | 0.00 | 3.43 | 1.00 |
| thr90_5 | ramp | 120/120 | 78 | 1.0 | 0.0 | - | - | - |
| thr90_5 | step | 60/60 | 0 | 0.0 | 0.0 | - | - | - |

## Forecast Error (MAE in percentage points of capacity)

| Method | all h15 | all h30 | all h60 | ramp h15 | ramp h30 | ramp h60 |
|---|---:|---:|---:|---:|---:|---:|
| forecast | 3.86 | 5.89 | 8.04 | 14.37 | 28.57 | 50.09 |
| linear | 4.60 | 7.10 | 10.61 | 14.01 | 26.49 | 47.37 |
| persistence | 3.49 | 5.73 | 8.50 | 18.98 | 34.64 | 48.44 |
| profile | 3.80 | 3.80 | 3.80 | 38.58 | 35.30 | 22.68 |

## Anomaly Detection

| Method | Scope | Detected / Total | Detection Rate | Median Delay (min) | False Ep/Day |
|---|---|---:|---:|---:|---:|
| robust_z | all | 300/300 | 1.00 | 2.0 | 0.00 |
| robust_z | ramp | 120/120 | 1.00 | 15.0 | - |
| robust_z | step | 60/60 | 1.00 | 2.0 | - |
| robust_z | offhours | 60/60 | 1.00 | 2.0 | - |
| robust_z | drop | 60/60 | 1.00 | 2.0 | - |
| thr80_1 | all | 180/300 | 0.60 | 37.5 | 0.00 |
| thr80_1 | ramp | 120/120 | 1.00 | 47.0 | - |
| thr80_1 | step | 60/60 | 1.00 | 1.0 | - |
| thr80_1 | offhours | 0/60 | 0.00 | n/a | - |
| thr80_1 | drop | 0/60 | 0.00 | n/a | - |
| thr80_5 | all | 180/300 | 0.60 | 41.5 | 0.00 |
| thr80_5 | ramp | 120/120 | 1.00 | 51.0 | - |
| thr80_5 | step | 60/60 | 1.00 | 5.0 | - |
| thr80_5 | offhours | 0/60 | 0.00 | n/a | - |
| thr80_5 | drop | 0/60 | 0.00 | n/a | - |
| thr90_1 | all | 180/300 | 0.60 | 49.0 | 0.00 |
| thr90_1 | ramp | 120/120 | 1.00 | 58.5 | - |
| thr90_1 | step | 60/60 | 1.00 | 1.0 | - |
| thr90_1 | offhours | 0/60 | 0.00 | n/a | - |
| thr90_1 | drop | 0/60 | 0.00 | n/a | - |
| thr90_5 | all | 180/300 | 0.60 | 53.0 | 0.00 |
| thr90_5 | ramp | 120/120 | 1.00 | 62.5 | - |
| thr90_5 | step | 60/60 | 1.00 | 5.0 | - |
| thr90_5 | offhours | 0/60 | 0.00 | n/a | - |
| thr90_5 | drop | 0/60 | 0.00 | n/a | - |
