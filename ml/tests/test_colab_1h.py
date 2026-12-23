"""Unit tests for upgraded Colab 1H features, causal invariance, labels, calibration, and simulator."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

COLAB_DIR = Path(__file__).resolve().parents[1] / "colab"
if str(COLAB_DIR) not in sys.path:
    sys.path.insert(0, str(COLAB_DIR))

from colab_1h_calibrate import (
    apply_platt_calibrator,
    compute_recency_weights,
    fit_platt_calibrator,
    select_confidence_threshold,
)
from colab_1h_features import FEATURE_NAMES_1H, build_features_and_labels
from colab_1h_sim import compute_classification_report, simulate_topk_fee_adjusted


def _make_synthetic_1h(n_bars: int = 120, symbols: tuple[str, ...] = ("AAA", "BBB")) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(7)
    rows_1h, rows_4h, rows_1d = [], [], []
    base_ts = int(pd.Timestamp("2026-01-05 02:00:00Z").timestamp())
    for sym in symbols:
        px = 1000.0
        for i in range(n_bars):
            ts = base_ts + i * 3600
            dt = pd.Timestamp(ts, unit="s", tz="UTC").tz_convert("Asia/Jakarta")
            ret = rng.normal(0.0005, 0.012)
            o = px
            c = max(50.0, px * (1.0 + ret))
            h = max(o, c) * (1.0 + abs(rng.normal(0.0, 0.004)))
            lo = min(o, c) * (1.0 - abs(rng.normal(0.0, 0.004)))
            vol = float(rng.integers(200_000, 1_500_000))
            rows_1h.append(
                {
                    "symbol": sym,
                    "ts_utc": ts,
                    "dt_wib": dt.strftime("%Y-%m-%d %H:%M:%S"),
                    "date": dt.strftime("%Y-%m-%d"),
                    "open": o,
                    "high": h,
                    "low": lo,
                    "close": c,
                    "volume": vol,
                    "value_idr": vol * c,
                }
            )
            px = c
        df_s = pd.DataFrame([r for r in rows_1h if r["symbol"] == sym])
        for d, grp in df_s.groupby("date"):
            rows_4h.append(
                {
                    "symbol": sym,
                    "ts_utc": int(grp["ts_utc"].iloc[0]),
                    "close": float(grp["close"].iloc[-1]),
                }
            )
            rows_1d.append(
                {
                    "symbol": sym,
                    "date": str(d),
                    "close": float(grp["close"].iloc[-1]),
                    "adj_close": float(grp["close"].iloc[-1]),
                    "volume": float(grp["volume"].sum()),
                    "value_idr": float(grp["value_idr"].sum()),
                    "frequency": 1200.0,
                    "foreign_net": float(rng.normal(0.0, 50_000.0)),
                    "foreign_available": True,
                    "frequency_available": True,
                }
            )
    return pd.DataFrame(rows_1h), pd.DataFrame(rows_4h), pd.DataFrame(rows_1d)


def test_colab_1h_features_are_causal() -> None:
    df_1h, df_4h, df_1d = _make_synthetic_1h(n_bars=120)
    base = build_features_and_labels(df_1h, df_4h, df_1d, horizon=4, breakout_thr=0.02, label_mode="fixed")
    assert all(c in base.columns for c in FEATURE_NAMES_1H)

    # Perturb only the future bars after cutoff_ts; past features must stay identical.
    ts_sorted = np.sort(df_1h["ts_utc"].unique())
    cutoff_ts = int(ts_sorted[80])
    df_1h_mod = df_1h.copy()
    df_1h_mod.loc[df_1h_mod["ts_utc"] > cutoff_ts, ["open", "high", "low", "close"]] *= 2.5
    mod = build_features_and_labels(df_1h_mod, df_4h, df_1d, horizon=4, breakout_thr=0.02, label_mode="fixed")

    b_past = base[base["ts_utc"] <= cutoff_ts][FEATURE_NAMES_1H].reset_index(drop=True)
    m_past = mod[mod["ts_utc"] <= cutoff_ts][FEATURE_NAMES_1H].reset_index(drop=True)
    pd.testing.assert_frame_equal(b_past, m_past, atol=1e-10, rtol=1e-10)


def test_colab_1h_label_modes_and_triple_barrier() -> None:
    df_1h, df_4h, df_1d = _make_synthetic_1h(n_bars=100)
    for mode in ("fixed", "direction_net", "atr_breakout", "triple_barrier"):
        out = build_features_and_labels(df_1h, df_4h, df_1d, horizon=6, breakout_thr=0.02, label_mode=mode)
        vals = set(out["label_breakout"].dropna().unique().tolist())
        assert vals.issubset({0.0, 1.0})


def test_classification_report_and_threshold_selector() -> None:
    rng = np.random.default_rng(1)
    y = np.array([0] * 160 + [1] * 40)
    p = np.where(y == 1, rng.uniform(0.65, 0.98, size=200), rng.uniform(0.02, 0.72, size=200))
    rep = compute_classification_report(y, p, target_precision=0.80, min_signals=15)
    assert rep["majority_baseline_acc"] == 0.8
    assert rep["roc_auc"] > 0.9
    assert rep["best_thr_target"] is not None
    assert rep["best_thr_target_precision"] >= 0.80

    params = fit_platt_calibrator(y, p)
    p_cal = apply_platt_calibrator(p, params)
    assert np.all((p_cal >= 0.0) & (p_cal <= 1.0))
    thr = select_confidence_threshold(y, p_cal, target_precision=0.80, min_signals=15)
    assert thr is not None and 0.5 <= thr <= 0.95

    w = compute_recency_weights(np.arange(10) * 86400.0, half_life_days=5.0)
    assert w is not None and w[-1] > w[0]


def test_simulator_gates_breadth_confidence_and_ara() -> None:
    df = pd.DataFrame(
        [
            {
                "symbol": "AAA",
                "ts_utc": 1,
                "pred": 0.90,
                "sim_ret": 0.05,
                "exec_value_idr": 1e10,
                "prev_close_1h": 100.0,
                "entry_open_1h": 135.0,  # locked ARA (+35%)
                "mkt_breadth": 0.60,
                "label_breakout": 1.0,
            },
            {
                "symbol": "BBB",
                "ts_utc": 1,
                "pred": 0.82,
                "sim_ret": 0.04,
                "exec_value_idr": 1e10,
                "prev_close_1h": 1000.0,
                "entry_open_1h": 1010.0,
                "mkt_breadth": 0.60,
                "label_breakout": 1.0,
            },
            {
                "symbol": "CCC",
                "ts_utc": 2,
                "pred": 0.95,
                "sim_ret": -0.05,
                "exec_value_idr": 1e10,
                "prev_close_1h": 1000.0,
                "entry_open_1h": 1000.0,
                "mkt_breadth": 0.20,  # below breadth_min
                "label_breakout": 0.0,
            },
        ]
    )
    res = simulate_topk_fee_adjusted(df, "pred", horizon=1, top_k=2, min_score=0.75, breadth_min=0.45, filter_ara=True, label_col="label_breakout")
    assert res["skipped_ara"] == 1
    assert res["skipped_regime"] == 1
    assert res["trades"] == 1
    assert res["precision_traded"] == 1.0
    assert res["total_return"] > 0.0
