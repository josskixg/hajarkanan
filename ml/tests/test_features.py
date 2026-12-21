"""Tests for deterministic feature engineering and missing IDX field honesty."""

import numpy as np
import pandas as pd

from hajarkanan_ml.features import FEATURE_NAMES, build_features
from hajarkanan_ml.universe import compute_point_in_time_universe


def _synthetic_bars(n_days: int = 120) -> pd.DataFrame:
    rng = np.random.default_rng(7)
    dates = pd.bdate_range("2024-06-03", periods=n_days).strftime("%Y-%m-%d")
    rows = []
    for sym, base in (("BBCA", 9000.0), ("BBRI", 5000.0)):
        rets = rng.normal(0.0005, 0.015, size=n_days)
        closes = base * np.cumprod(1.0 + rets)
        for d, c in zip(dates, closes):
            vol = float(rng.integers(5_000_000, 20_000_000))
            rows.append(
                {
                    "symbol": sym,
                    "date": d,
                    "open": float(c * 0.995),
                    "high": float(c * 1.015),
                    "low": float(c * 0.985),
                    "close": float(c),
                    "adj_close": float(c),
                    "volume": vol,
                    "value_idr": float(c * vol),
                    "frequency": np.nan,
                    "foreign_buy": np.nan,
                    "foreign_sell": np.nan,
                    "foreign_net": np.nan,
                    "foreign_available": False,
                    "frequency_available": False,
                    "is_suspended": False,
                }
            )
    return pd.DataFrame(rows)


def test_features_deterministic_and_honest_nans() -> None:
    bars = compute_point_in_time_universe(_synthetic_bars())
    f1 = build_features(bars)
    f2 = build_features(bars)

    for col in FEATURE_NAMES:
        assert col in f1.columns
    pd.testing.assert_frame_equal(f1[FEATURE_NAMES], f2[FEATURE_NAMES])

    # Unavailable foreign & frequency fields MUST stay NaN (never fabricated zeros).
    for col in ("foreign_net_ratio", "foreign_net_5d_ratio", "freq_ratio_20d", "avg_value_per_freq_log"):
        assert f1[col].isna().all(), f"Expected all-NaN for unavailable feature {col}"

    # Non-IDX technical features should be populated after warmup.
    tail = f1[f1["date"] == f1["date"].max()]
    assert tail["ret_5d"].notna().all()
    assert tail["rsi_14"].between(0.0, 100.0).all()
    assert tail["mkt_breadth_ma20"].between(0.0, 1.0).all()


def test_features_no_lookahead() -> None:
    bars = _synthetic_bars(80)
    cut_date = sorted(bars["date"].unique())[59]
    f_short = build_features(compute_point_in_time_universe(bars[bars["date"] <= cut_date].copy()))
    f_full = build_features(compute_point_in_time_universe(bars.copy()))
    f_full_cut = f_full[f_full["date"] <= cut_date].reset_index(drop=True)

    pd.testing.assert_frame_equal(
        f_short[FEATURE_NAMES].reset_index(drop=True),
        f_full_cut[FEATURE_NAMES].reset_index(drop=True),
        atol=1e-9,
        rtol=1e-9,
    )
