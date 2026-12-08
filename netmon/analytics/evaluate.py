"""Offline evaluation runner over synthetic dataset directories."""

from __future__ import annotations

import argparse
import csv
import json
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np

from netmon.analytics.engine import Engine
from netmon.analytics.metrics import (
    ANOMALY_SCOPES,
    SAT_SCOPES,
    pool_anomaly,
    pool_saturation,
    score_anomaly,
    score_forecast,
    score_saturation,
)
from netmon.config import Params, load_params
from netmon.contracts import Sample, saturation_intervals
from netmon.db import connect

SAT_METHODS: tuple[str, ...] = (
    "forecast",
    "linear",
    "thr80_1",
    "thr80_5",
    "thr90_1",
    "thr90_5",
)
FORECAST_METHODS: tuple[str, ...] = ("forecast", "linear", "persistence", "profile")
ANOMALY_METHODS: tuple[str, ...] = (
    "robust_z",
    "thr80_1",
    "thr80_5",
    "thr90_1",
    "thr90_5",
)


def _parse_iso(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt


def discover_dataset_dirs(paths: list[str]) -> list[Path]:
    """Resolve dataset directories directly or one level below parent folders."""
    found: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if (p / "meta.json").is_file():
            found.append(p)
        elif p.is_dir():
            subs = sorted(sub for sub in p.iterdir() if sub.is_dir() and (sub / "meta.json").is_file())
            if not subs:
                raise FileNotFoundError(f"No dataset directories with meta.json found under {p}")
            found.extend(subs)
        else:
            raise FileNotFoundError(f"Dataset path does not exist: {p}")
    return found


def _load_dataset(ds_dir: Path) -> tuple[dict[str, Any], list[Sample], list[Sample], list[tuple[str, int, int]]]:
    meta = json.loads((ds_dir / "meta.json").read_text(encoding="utf-8"))
    test_start = _parse_iso(meta["test_start"])
    interval_s = int(meta["interval_s"])

    history: list[Sample] = []
    test_samples: list[Sample] = []
    with (ds_dir / "samples.csv").open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            s = Sample(time=_parse_iso(row["time"]), util=float(row["util"]))
            if s.time < test_start:
                history.append(s)
            else:
                test_samples.append(s)

    n_test = len(test_samples)
    labels: list[tuple[str, int, int]] = []
    labels_path = ds_dir / "labels.csv"
    if labels_path.is_file():
        with labels_path.open(encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                st = _parse_iso(row["start_time"])
                et = _parse_iso(row["end_time"])
                s_idx = max(0, round((st - test_start).total_seconds() / interval_s))
                e_idx = min(n_test, round((et - test_start).total_seconds() / interval_s))
                if e_idx > s_idx:
                    labels.append((row["kind"], s_idx, e_idx))

    return meta, history, test_samples, labels


def _evaluate_dataset(
    ds_dir: Path,
    params: Params,
) -> dict[str, Any]:
    meta, history, test_samples, labels = _load_dataset(ds_dir)
    interval_s = int(meta["interval_s"])
    n_test = len(test_samples)
    test_utils = np.array([s.util for s in test_samples], dtype=float)

    engine = Engine(params, history)

    open_ep: dict[tuple[str, str], int] = {}
    sat_episodes: dict[str, list[tuple[int, int]]] = {m: [] for m in SAT_METHODS}
    anom_episodes: dict[str, list[tuple[int, int]]] = {m: [] for m in ANOMALY_METHODS}

    horizons = params.forecast_horizons
    preds_by_method: dict[str, dict[int, np.ndarray]] = {
        m: {h: np.full(n_test, np.nan, dtype=float) for h in horizons}
        for m in FORECAST_METHODS
    }
    truth_by_h: dict[int, np.ndarray] = {
        h: np.full(n_test, np.nan, dtype=float) for h in horizons
    }

    for idx, sample in enumerate(test_samples):
        out = engine.update(sample)

        for fc in out.forecasts:
            if fc.method in preds_by_method and fc.horizon in preds_by_method[fc.method]:
                preds_by_method[fc.method][fc.horizon][idx] = fc.util_pred

        for h in horizons:
            if idx + h < n_test:
                truth_by_h[h][idx] = test_utils[idx + h]
                preds_by_method["persistence"][h][idx] = sample.util
                t_future = sample.time + timedelta(seconds=h * interval_s)
                preds_by_method["profile"][h][idx] = engine.profile.expected(t_future)

        for al in out.alerts:
            key = (al.method, al.kind)
            if al.action == "raise":
                open_ep[key] = idx
            elif al.action == "clear":
                start_idx = open_ep.pop(key, None)
                if start_idx is not None:
                    if al.method in sat_episodes and al.kind in ("saturation_warning", "threshold"):
                        sat_episodes[al.method].append((start_idx, idx))
                    if al.method in anom_episodes and al.kind in (
                        "anomaly_high",
                        "anomaly_low",
                        "threshold",
                    ):
                        anom_episodes[al.method].append((start_idx, idx))

    for (method, kind), start_idx in open_ep.items():
        if method in sat_episodes and kind in ("saturation_warning", "threshold"):
            sat_episodes[method].append((start_idx, n_test))
        if method in anom_episodes and kind in ("anomaly_high", "anomaly_low", "threshold"):
            anom_episodes[method].append((start_idx, n_test))

    sat_ivs = saturation_intervals(test_utils)
    sat_kinds: list[str] = []
    for s, e in sat_ivs:
        matched_kind = "other"
        for k, ls, le in labels:
            if k in ("ramp", "step") and ls < e and le > s:
                matched_kind = k
                break
        sat_kinds.append(matched_kind)

    sat_scores = {
        m: score_saturation(sat_episodes[m], sat_ivs, n_test, sat_kinds, interval_s=interval_s)
        for m in SAT_METHODS
    }
    anom_scores = {
        m: score_anomaly(anom_episodes[m], labels, n_samples=n_test, interval_s=interval_s)
        for m in ANOMALY_METHODS
    }

    ramp_mask = np.zeros(n_test, dtype=bool)
    for k, ls, le in labels:
        if k == "ramp":
            ramp_mask[max(0, ls) : min(n_test, le)] = True

    return {
        "meta": meta,
        "sat_scores": sat_scores,
        "anom_scores": anom_scores,
        "preds_by_method": preds_by_method,
        "truth_by_h": truth_by_h,
        "ramp_mask": ramp_mask,
    }


def _fmt(val: float | None, decimals: int = 2) -> str:
    if val is None:
        return "n/a"
    return f"{val:.{decimals}f}"


def evaluate(
    data_dirs: list[str],
    out_dir: str,
    *,
    params_path: str = "config/params.yaml",
    to_db: bool = False,
) -> list[tuple[str, str, str, float | None]]:
    """Run offline evaluation across datasets, write CSV/MD reports, and optionally upsert DB."""
    datasets = discover_dataset_dirs(data_dirs)
    params = load_params("synthetic", params_path)

    per_run = [_evaluate_dataset(d, params) for d in datasets]

    pooled_sat = {
        m: pool_saturation([r["sat_scores"][m] for r in per_run]) for m in SAT_METHODS
    }
    pooled_anom = {
        m: pool_anomaly([r["anom_scores"][m] for r in per_run]) for m in ANOMALY_METHODS
    }

    rows: list[tuple[str, str, str, float | None]] = []

    # Saturation rows
    for method in SAT_METHODS:
        res = pooled_sat[method]
        for scope in SAT_SCOPES:
            sc = res["by_scope"][scope]
            rows.append((method, "events_total", scope, float(sc["events_total"])))
            rows.append((method, "events_detected", scope, float(sc["events_detected"])))
            rows.append(
                (method, "events_warned_before_onset", scope, float(sc["events_warned_before_onset"]))
            )
            rows.append((method, "median_lead_min", scope, sc["median_lead_min"]))
            rows.append((method, "p25_lead_min", scope, sc["p25_lead_min"]))
        rows.append((method, "false_episodes_per_day", "all", res["false_episodes_per_day"]))
        rows.append((method, "false_alarm_min_per_day", "all", res["false_alarm_min_per_day"]))
        rows.append((method, "precision", "all", res["precision"]))

    # Forecast MAE rows (pooled across all samples of all runs)
    all_ramp_mask = np.concatenate([r["ramp_mask"] for r in per_run])
    forecast_mae: dict[tuple[str, str], float | None] = {}
    for h in params.forecast_horizons:
        truth_all = np.concatenate([r["truth_by_h"][h] for r in per_run])
        for method in FORECAST_METHODS:
            preds_all = np.concatenate([r["preds_by_method"][method][h] for r in per_run])
            mae_all = score_forecast(preds_all, truth_all)
            mae_ramp = score_forecast(preds_all, truth_all, all_ramp_mask)
            rows.append((method, "mae_pp", f"h{h}", mae_all))
            rows.append((method, "mae_pp", f"ramp_h{h}", mae_ramp))
            forecast_mae[(method, f"h{h}")] = mae_all
            forecast_mae[(method, f"ramp_h{h}")] = mae_ramp

    # Anomaly rows
    for method in ANOMALY_METHODS:
        res = pooled_anom[method]
        for scope in ANOMALY_SCOPES:
            sc = res["by_scope"][scope]
            rows.append((method, "anomaly_events_total", scope, float(sc["events_total"])))
            rows.append((method, "anomaly_events_detected", scope, float(sc["events_detected"])))
            rows.append((method, "anomaly_detection_rate", scope, sc["detection_rate"]))
            rows.append((method, "anomaly_median_delay_min", scope, sc["median_delay_min"]))
        rows.append(
            (method, "anomaly_false_episodes_per_day", "all", res["false_episodes_per_day"])
        )

    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    with (out_path / "eval_metrics.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["method", "metric", "scope", "value"])
        for method, metric, scope, value in rows:
            writer.writerow([method, metric, scope, "" if value is None else f"{value:.6f}"])

    report = _render_report(
        metas=[r["meta"] for r in per_run],
        params=params,
        pooled_sat=pooled_sat,
        forecast_mae=forecast_mae,
        pooled_anom=pooled_anom,
    )
    (out_path / "eval_report.md").write_text(report, encoding="utf-8")

    if to_db:
        with connect() as conn:
            with conn.cursor() as cur:
                for method, metric, scope, value in rows:
                    cur.execute(
                        """
                        INSERT INTO eval_results (method, metric, scope, value)
                        VALUES (%s, %s, %s, %s)
                        ON CONFLICT (method, metric, scope) DO UPDATE
                        SET value = EXCLUDED.value
                        """,
                        (method, metric, scope, value),
                    )
            conn.commit()

    return rows


def _render_report(
    metas: list[dict[str, Any]],
    params: Params,
    pooled_sat: dict[str, dict[str, Any]],
    forecast_mae: dict[tuple[str, str], float | None],
    pooled_anom: dict[str, dict[str, Any]],
) -> str:
    seeds = [m.get("seed") for m in metas]
    run_ids = [m.get("run_id") for m in metas]
    lines: list[str] = [
        "# Evaluation Report (Synthetic Data)",
        "",
        f"Evaluated on {len(metas)} synthetic dataset(s): run_ids={run_ids}, seeds={seeds}.",
        "",
        "## Frozen Parameters (`synthetic`)",
        "",
        "```json",
        json.dumps(asdict(params), indent=2),
        "```",
        "",
        "## Saturation Warning",
        "",
        "| Method | Scope | Detected / Total | Warned Before Onset | Median Lead (min) | P25 Lead (min) | False Ep/Day | False Min/Day | Precision |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for method in SAT_METHODS:
        res = pooled_sat[method]
        for scope in SAT_SCOPES:
            sc = res["by_scope"][scope]
            fe_day = _fmt(res["false_episodes_per_day"]) if scope == "all" else "-"
            fm_day = _fmt(res["false_alarm_min_per_day"]) if scope == "all" else "-"
            prec = _fmt(res["precision"]) if scope == "all" else "-"
            lines.append(
                f"| {method} | {scope} | {sc['events_detected']}/{sc['events_total']} | "
                f"{sc['events_warned_before_onset']} | {_fmt(sc['median_lead_min'], 1)} | "
                f"{_fmt(sc['p25_lead_min'], 1)} | {fe_day} | {fm_day} | {prec} |"
            )

    lines.extend(
        [
            "",
            "## Forecast Error (MAE in percentage points of capacity)",
            "",
            "| Method | "
            + " | ".join(
                [f"all h{h}" for h in params.forecast_horizons]
                + [f"ramp h{h}" for h in params.forecast_horizons]
            )
            + " |",
            "|---|" + "---:|" * (2 * len(params.forecast_horizons)),
        ]
    )
    for method in FORECAST_METHODS:
        vals = [
            _fmt(forecast_mae[(method, f"h{h}")]) for h in params.forecast_horizons
        ] + [
            _fmt(forecast_mae[(method, f"ramp_h{h}")]) for h in params.forecast_horizons
        ]
        lines.append(f"| {method} | " + " | ".join(vals) + " |")

    lines.extend(
        [
            "",
            "## Anomaly Detection",
            "",
            "| Method | Scope | Detected / Total | Detection Rate | Median Delay (min) | False Ep/Day |",
            "|---|---|---:|---:|---:|---:|",
        ]
    )
    for method in ANOMALY_METHODS:
        res = pooled_anom[method]
        for scope in ANOMALY_SCOPES:
            sc = res["by_scope"][scope]
            fe_day = _fmt(res["false_episodes_per_day"]) if scope == "all" else "-"
            lines.append(
                f"| {method} | {scope} | {sc['events_detected']}/{sc['events_total']} | "
                f"{_fmt(sc['detection_rate'])} | {_fmt(sc['median_delay_min'], 1)} | {fe_day} |"
            )

    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Evaluate netmon analytics on synthetic datasets.")
    parser.add_argument("--data", nargs="+", required=True, help="Dataset directory path(s).")
    parser.add_argument("--out", required=True, help="Output directory for report and CSV.")
    parser.add_argument("--params", default="config/params.yaml", help="Path to params.yaml.")
    parser.add_argument("--to-db", action="store_true", help="Upsert metrics into eval_results.")
    args = parser.parse_args(argv)
    evaluate(args.data, args.out, params_path=args.params, to_db=args.to_db)


if __name__ == "__main__":
    main()
