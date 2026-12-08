"""Hand-computed metric tests and tiny-fixture evaluation tests."""

from __future__ import annotations

import csv
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest

from netmon.analytics.evaluate import evaluate
from netmon.analytics.metrics import (
    pool_saturation,
    score_anomaly,
    score_forecast,
    score_saturation,
)


def test_score_saturation_hand_computed() -> None:
    # 1 day = 1440 samples.
    # Two saturation intervals:
    # - sat 0 (ramp): [200, 220) -> lookback starts at 80
    # - sat 1 (step): [600, 620) -> lookback starts at 480
    sat_ivs = [(200, 220), (600, 620)]
    kinds = ["ramp", "step"]

    # Episodes:
    # - (50, 100): raised at 50, active in [80, 220) -> TP for sat 0! Lead = min(120, 200 - 50) = 120.
    #              Active on [50, 100). Sat 0 is at 200; lookahead 60 means [140, 200] is covered.
    #              So [50, 100) has NO saturation within 60 min -> 50 false alarm minutes!
    # - (180, 225): also overlaps sat 0, later than 50 -> earliest stays 50; TP episode.
    #              [220, 225) has 5 trailing minutes after sat 0 ends -> 5 false alarm minutes.
    # - (605, 625): overlaps sat 1 [480, 620) -> TP for sat 1, raised after onset -> lead = 0, not warned before onset.
    #              [620, 625) has 5 trailing minutes after sat 1 ends -> 5 false alarm minutes.
    # - (900, 910): no sat overlap -> FP episode (10 false alarm min).
    alerts = [(50, 100), (180, 225), (605, 625), (900, 910)]

    res = score_saturation(alerts, sat_ivs, n_samples=1440, kinds=kinds, interval_s=60)
    assert res["total_episodes"] == 4
    assert res["tp_episodes"] == 3
    assert res["fp_episodes"] == 1
    assert res["precision"] == pytest.approx(0.75)
    assert res["false_episodes_per_day"] == pytest.approx(1.0)
    assert res["false_alarm_min"] == pytest.approx(70.0)
    assert res["false_alarm_min_per_day"] == pytest.approx(70.0)

    assert res["by_scope"]["all"]["events_total"] == 2
    assert res["by_scope"]["all"]["events_detected"] == 2
    assert res["by_scope"]["all"]["events_warned_before_onset"] == 1
    assert res["by_scope"]["all"]["median_lead_min"] == pytest.approx(60.0)
    assert res["by_scope"]["all"]["p25_lead_min"] == pytest.approx(30.0)

    assert res["by_scope"]["ramp"]["events_total"] == 1
    assert res["by_scope"]["ramp"]["median_lead_min"] == pytest.approx(120.0)
    assert res["by_scope"]["step"]["events_total"] == 1
    assert res["by_scope"]["step"]["events_warned_before_onset"] == 0
    assert res["by_scope"]["step"]["median_lead_min"] == pytest.approx(0.0)


def test_pool_saturation_pools_raw_leads_not_medians() -> None:
    # Seed 1: 1 event with lead 10 (median=10).
    r1 = score_saturation([(90, 110)], [(100, 110)], 1440, ["ramp"])
    # Seed 2: 3 events with leads 20, 30, 40 (median=30).
    r2 = score_saturation(
        [(180, 210), (470, 510), (760, 810)],
        [(200, 210), (500, 510), (800, 810)],
        1440,
        ["ramp", "ramp", "ramp"],
    )
    pooled = pool_saturation([r1, r2])
    # Average of medians would be (10 + 30)/2 = 20. Pooled median of [10, 20, 30, 40] is 25.
    assert pooled["by_scope"]["ramp"]["median_lead_min"] == pytest.approx(25.0)
    assert pooled["by_scope"]["ramp"]["events_total"] == 4


def test_score_forecast_hand_computed() -> None:
    preds = [0.20, 0.50, float("nan"), 0.80]
    truth = [0.25, 0.40, 0.90, 0.70]
    # All finite: | -0.05 | = 0.05, | 0.10 | = 0.10, | 0.10 | = 0.10 -> mean 0.25/3 -> *100 = 25/3 pp
    assert score_forecast(preds, truth) == pytest.approx(100.0 * (0.05 + 0.10 + 0.10) / 3.0)
    # Masked to indices 1..3 (index 2 is NaN): mean of [0.10, 0.10] * 100 = 10.0 pp
    assert score_forecast(preds, truth, mask=[False, True, True, True]) == pytest.approx(10.0)
    assert score_forecast([float("nan")], [0.5]) is None


def test_score_anomaly_hand_computed() -> None:
    labels = [
        ("ramp", 100, 150),
        ("offhours", 200, 240),
        ("drop", 300, 340),
        ("benign_ramp", 400, 440),
        ("benign_burst", 500, 504),
    ]
    # Alerts:
    # - (105, 160): hits ramp (delay 5)
    # - (200, 230): hits offhours (delay 0)
    # - (405, 430): overlaps benign_ramp -> neutral (not hit, not FP)
    # - (700, 710): outside everything -> FP
    alerts = [(105, 160), (200, 230), (405, 430), (700, 710)]

    res = score_anomaly(alerts, labels, n_samples=1440, interval_s=60)
    assert res["false_episodes"] == 1
    assert res["false_episodes_per_day"] == pytest.approx(1.0)
    assert res["by_scope"]["all"]["events_total"] == 3
    assert res["by_scope"]["all"]["events_detected"] == 2
    assert res["by_scope"]["all"]["detection_rate"] == pytest.approx(2.0 / 3.0)
    assert res["by_scope"]["all"]["median_delay_min"] == pytest.approx(2.5)
    assert res["by_scope"]["drop"]["events_detected"] == 0
    assert res["by_scope"]["ramp"]["median_delay_min"] == pytest.approx(5.0)


def test_evaluate_on_tiny_fixtures_and_to_db(tmp_path: Path) -> None:
    out_dir = tmp_path / "results-tiny"
    rows = evaluate(["fixtures/tiny"], str(out_dir), to_db=False)
    assert len(rows) > 0

    report_path = out_dir / "eval_report.md"
    csv_path = out_dir / "eval_metrics.csv"
    assert report_path.is_file()
    assert csv_path.is_file()

    report_text = report_path.read_text(encoding="utf-8")
    assert "synthetic data" in report_text.lower()
    assert "tiny-0" in report_text
    assert "warn_confirm" in report_text

    with csv_path.open(encoding="utf-8") as f:
        parsed = list(csv.DictReader(f))
    lookup = {(r["method"], r["metric"], r["scope"]): r["value"] for r in parsed}
    assert float(lookup[("forecast", "events_warned_before_onset", "ramp")]) == 1.0
    assert float(lookup[("forecast", "median_lead_min", "ramp")]) > 0.0
    assert float(lookup[("persistence", "mae_pp", "h15")]) >= 0.0
    assert float(lookup[("profile", "mae_pp", "h15")]) >= 0.0

    # Verify --to-db executes upserts cleanly with a fake DB connection.
    executed: list[tuple[str, tuple]] = []
    committed = [False]

    class FakeCursor:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, sql: str, params=()):
            executed.append((sql, params))

    class FakeConn:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def cursor(self):
            return FakeCursor()

        def commit(self):
            committed[0] = True

    with patch("netmon.analytics.evaluate.connect", return_value=FakeConn()):
        evaluate(["fixtures/tiny"], str(tmp_path / "results-db"), to_db=True)

    assert committed[0]
    assert len(executed) == len(rows)
    assert all("INSERT INTO eval_results" in sql for sql, _ in executed)
