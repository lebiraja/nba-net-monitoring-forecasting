"""Unit tests for DailyProfile, Episode, detectors, and Engine causality."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from netmon.analytics.anomaly import RobustZ
from netmon.analytics.baselines import Threshold
from netmon.analytics.engine import Engine
from netmon.analytics.episode import Episode
from netmon.analytics.forecast import LinearForecaster, TrendForecaster
from netmon.analytics.profile import DailyProfile
from netmon.config import load_params
from netmon.contracts import EPOCH_HISTORY, EPOCH_TEST, Sample


def _make_history(days: int = 14, *, weekday_only: bool = False) -> list[Sample]:
    rng = np.random.default_rng(123)
    samples: list[Sample] = []
    start = EPOCH_HISTORY
    for i in range(days * 1440):
        t = start + timedelta(minutes=i)
        if weekday_only and t.weekday() >= 5:
            continue
        m = i % 1440
        wf = 0.5 if t.weekday() >= 5 else 1.0
        base = (0.325 - 0.225 * np.cos(2.0 * np.pi * (m - 180) / 1440.0)) * wf
        util = float(np.clip(base + rng.normal(0.0, 0.01), 0.0, 1.0))
        samples.append(Sample(time=t, util=util))
    return samples


def test_daily_profile_empty_and_fit() -> None:
    empty = DailyProfile.empty()
    assert empty.is_empty
    assert empty.expected(EPOCH_TEST) == 0.0
    assert empty.mad(EPOCH_TEST) == 0.0

    assert DailyProfile.fit([]).is_empty

    hist = _make_history(days=7)
    prof = DailyProfile.fit(hist)
    assert not prof.is_empty
    # Thursday 12:00 vs Saturday 12:00 should reflect the 0.5 weekend factor.
    thu_noon = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)
    sat_noon = datetime(2026, 1, 17, 12, 0, tzinfo=UTC)
    assert prof.expected(thu_noon) > 1.5 * prof.expected(sat_noon)
    assert prof.mad(thu_noon) > 0.0

    # Weekday-only history falls back gracefully on weekend timestamps.
    wd_hist = _make_history(days=2, weekday_only=True)
    wd_prof = DailyProfile.fit(wd_hist)
    assert wd_prof.expected(sat_noon) == pytest.approx(wd_prof.expected(thu_noon), abs=1e-9)


def test_episode_hysteresis() -> None:
    with pytest.raises(ValueError):
        Episode(0, 1)
    with pytest.raises(ValueError):
        Episode(1, 0)

    ep = Episode(confirm=3, clear=2)
    assert ep.step(True) is None
    assert ep.step(False) is None  # reset confirm streak
    assert ep.step(True) is None
    assert ep.step(True) is None
    assert ep.step(True) == "raise"
    assert ep.active

    # Hysteresis: condition=False, clear_condition=False keeps active without advancing clear.
    assert ep.step(False, clear_condition=False) is None
    assert ep.step(False, clear_condition=False) is None
    assert ep.active

    assert ep.step(False, clear_condition=True) is None
    assert ep.step(False, clear_condition=True) == "clear"
    assert not ep.active


def test_causality_prefix_equals_full_up_to_cut() -> None:
    params = load_params("synthetic")
    history = _make_history(days=7)
    rng = np.random.default_rng(7)

    test_samples: list[Sample] = []
    for i in range(400):
        t = EPOCH_TEST + timedelta(minutes=i)
        m = i % 1440
        wf = 0.5 if t.weekday() >= 5 else 1.0
        base = (0.325 - 0.225 * np.cos(2.0 * np.pi * (m - 180) / 1440.0)) * wf
        inj = 0.0
        if 150 <= i < 230:
            inj = (i - 149) / 80.0 * (1.0 - base)
        util = float(np.clip(base + inj + rng.normal(0.0, 0.005), 0.0, 1.0))
        test_samples.append(Sample(time=t, util=util))

    cut = 210
    eng_full = Engine(params, history)
    out_full = [eng_full.update(s) for s in test_samples]

    eng_prefix = Engine(params, history)
    out_prefix = [eng_prefix.update(s) for s in test_samples[:cut]]

    assert out_prefix == out_full[:cut]


def test_clean_ramp_warns_before_onset() -> None:
    params = load_params("synthetic")
    history = _make_history(days=7)
    # Build one test day (Thursday 2026-01-15) with a clean 60-min ramp 14:00->15:00 held 20m.
    samples: list[Sample] = []
    ramp_start = 14 * 60
    ramp_peak = ramp_start + 60
    ramp_end = ramp_peak + 20
    for i in range(1440):
        t = EPOCH_TEST + timedelta(minutes=i)
        base = 0.325 - 0.225 * np.cos(2.0 * np.pi * (i - 180) / 1440.0)
        inj = 0.0
        if ramp_start <= i < ramp_peak:
            inj = (i - ramp_start + 1) / 60.0 * (1.0 - base)
        elif ramp_peak <= i < ramp_end:
            inj = 1.0 - base
        samples.append(Sample(time=t, util=float(np.clip(base + inj, 0.0, 1.0))))

    eng = Engine(params, history)
    raised_forecast = []
    first_sat_idx = next(i for i, s in enumerate(samples) if s.util >= 0.95)
    for i, s in enumerate(samples):
        out = eng.update(s)
        for al in out.alerts:
            if al.method == "forecast" and al.action == "raise":
                raised_forecast.append((i, al))

    assert len(raised_forecast) == 1
    raise_idx, alert = raised_forecast[0]
    assert raise_idx < first_sat_idx
    assert alert.eta is not None
    assert alert.eta > alert.raised_at


def test_trend_forecaster_emits_theilsen_ci_bounds() -> None:
    params = load_params("synthetic")
    rng = np.random.default_rng(11)
    history = _make_history(days=7)
    tf = TrendForecaster(params, DailyProfile.fit(history))
    lf = LinearForecaster(params)

    last_tf_fcs = []
    last_lf_fcs = []
    for i in range(params.window + 10):
        t = EPOCH_TEST + timedelta(minutes=i)
        base = 0.325 - 0.225 * np.cos(2.0 * np.pi * (i - 180) / 1440.0)
        util = float(np.clip(base + rng.normal(0.0, 0.025), 0.0, 1.0))
        out_t = tf.update(Sample(time=t, util=util))
        out_l = lf.update(Sample(time=t, util=util))
        if out_t.forecasts:
            last_tf_fcs = out_t.forecasts
        if out_l.forecasts:
            last_lf_fcs = out_l.forecasts

    assert len(last_tf_fcs) == len(params.forecast_horizons)
    for fc in last_tf_fcs:
        assert fc.util_low is not None
        assert fc.util_high is not None
        assert 0.0 <= fc.util_low <= fc.util_pred <= fc.util_high <= 1.0
    assert any(fc.util_high > fc.util_low for fc in last_tf_fcs)
    widths = [fc.util_high - fc.util_low for fc in last_tf_fcs]
    assert widths[-1] >= widths[0]

    for fc in last_lf_fcs:
        assert fc.util_low is None
        assert fc.util_high is None


def test_flat_noisy_series_raises_nothing() -> None:
    params = load_params("synthetic")
    rng = np.random.default_rng(99)
    history = _make_history(days=7)
    eng = Engine(params, history)

    for i in range(720):
        t = EPOCH_TEST + timedelta(minutes=i)
        m = i % 1440
        base = 0.325 - 0.225 * np.cos(2.0 * np.pi * (m - 180) / 1440.0)
        util = float(np.clip(base + rng.normal(0.0, 0.01), 0.0, 1.0))
        out = eng.update(Sample(time=t, util=util))
        assert out.alerts == []


def test_step_gives_zero_or_small_lead() -> None:
    params = load_params("synthetic")
    history = _make_history(days=7)
    eng = Engine(params, history)

    step_idx = 600
    raised_idx: int | None = None
    for i in range(700):
        t = EPOCH_TEST + timedelta(minutes=i)
        base = 0.325 - 0.225 * np.cos(2.0 * np.pi * (i - 180) / 1440.0)
        util = 0.98 if step_idx <= i < step_idx + 25 else base
        out = eng.update(Sample(time=t, util=util))
        for al in out.alerts:
            if al.method == "forecast" and al.action == "raise" and raised_idx is None:
                raised_idx = i

    assert raised_idx is not None
    lead = step_idx - raised_idx
    assert lead <= 0  # step cannot be warned long before onset


def test_gap_clears_forecaster_window() -> None:
    params = load_params("synthetic")
    prof = DailyProfile.empty()
    tf = TrendForecaster(params, prof)
    lf = LinearForecaster(params)

    for i in range(params.window):
        t = EPOCH_TEST + timedelta(minutes=i)
        out_t = tf.update(Sample(time=t, util=0.2))
        out_l = lf.update(Sample(time=t, util=0.2))
        if i < params.window - 1:
            assert out_t.forecasts == []
            assert out_l.forecasts == []
        else:
            assert len(out_t.forecasts) == len(params.forecast_horizons)
            assert len(out_l.forecasts) == len(params.forecast_horizons)

    # Gap of 3 minutes (> 2 * 60s) clears window; next sample gives no output.
    t_gap = EPOCH_TEST + timedelta(minutes=params.window + 3)
    assert tf.update(Sample(time=t_gap, util=0.2)) == tf.update(Sample(time=t_gap + timedelta(minutes=1), util=0.2))
    assert tf.update(Sample(time=t_gap + timedelta(minutes=2), util=0.2)).forecasts == []
    assert lf.update(Sample(time=t_gap, util=0.2)).forecasts == []


def test_robust_z_silent_when_empty_and_detects_high_low() -> None:
    params = load_params("synthetic")
    silent = RobustZ(params, DailyProfile.empty())
    for i in range(20):
        out = silent.update(Sample(time=EPOCH_TEST + timedelta(minutes=i), util=0.99))
        assert out.alerts == []

    # Constant baseline 0.30 -> MAD=0 -> scale=mad_floor=0.03 -> z threshold = 4 -> delta > 0.12.
    hist = [Sample(time=EPOCH_HISTORY + timedelta(minutes=i), util=0.30) for i in range(1440)]
    rz = RobustZ(params, DailyProfile.fit(hist))
    events = []
    for i in range(40):
        u = 0.30
        if 5 <= i < 10:
            u = 0.55  # z > 8
        elif 25 <= i < 30:
            u = 0.05  # z < -8
        out = rz.update(Sample(time=EPOCH_TEST + timedelta(minutes=i), util=u))
        events.extend(out.alerts)

    assert [(e.action, e.kind) for e in events] == [
        ("raise", "anomaly_high"),
        ("clear", "anomaly_high"),
        ("raise", "anomaly_low"),
        ("clear", "anomaly_low"),
    ]


def test_threshold_baselines() -> None:
    params = load_params("synthetic")
    thr = Threshold(0.80, 5, params)
    assert thr.method == "thr80_5"
    # 4 samples >= 0.80 should not raise.
    for i in range(4):
        assert thr.update(Sample(time=EPOCH_TEST + timedelta(minutes=i), util=0.82)).alerts == []
    # 5th consecutive sample >= 0.80 raises.
    out = thr.update(Sample(time=EPOCH_TEST + timedelta(minutes=4), util=0.82))
    assert len(out.alerts) == 1
    assert out.alerts[0].action == "raise"
    assert out.alerts[0].method == "thr80_5"
