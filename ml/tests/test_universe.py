"""Tests for point-in-time liquid universe computation (no lookahead bias)."""

import pandas as pd

from hajarkanan_ml.universe import compute_point_in_time_universe


def _make_bars(values_a: list[float], vols_a: list[float] | None = None) -> pd.DataFrame:
    dates = pd.bdate_range("2025-01-02", periods=len(values_a)).strftime("%Y-%m-%d")
    vols = vols_a if vols_a is not None else [1_000_000.0] * len(values_a)
    rows = []
    for d, val, vol in zip(dates, values_a, vols):
        rows.append(
            {
                "symbol": "TEST",
                "date": d,
                "open": 1000.0,
                "high": 1010.0,
                "low": 990.0,
                "close": 1000.0,
                "adj_close": 1000.0,
                "volume": vol,
                "value_idr": val,
                "is_suspended": vol <= 0,
            }
        )
    return pd.DataFrame(rows)


def test_no_lookahead_in_median_value() -> None:
    # First 25 days illiquid (500M IDR), next 25 days hugely liquid (100B IDR).
    vals_short = [500_000_000.0] * 25
    vals_full = vals_short + [100_000_000_000.0] * 25

    u_short = compute_point_in_time_universe(_make_bars(vals_short), min_median_value_idr=1_000_000_000.0, window_days=20)
    u_full = compute_point_in_time_universe(_make_bars(vals_full), min_median_value_idr=1_000_000_000.0, window_days=20)

    # First 25 rows must be IDENTICAL regardless of future bars.
    pd.testing.assert_series_equal(
        u_short["median_value_20d"].reset_index(drop=True),
        u_full["median_value_20d"].iloc[:25].reset_index(drop=True),
        check_names=False,
    )
    assert u_full["in_liquid_universe"].iloc[:25].any() == False  # noqa: E712
    # Warmup first 19 days must be NaN / ineligible.
    assert u_full["median_value_20d"].iloc[:19].isna().all()
    # After 10+ days of 100B IDR inside 20d window, median jumps >= 1B.
    assert u_full["in_liquid_universe"].iloc[-1] == True  # noqa: E712


def test_suspended_days_excluded_from_universe() -> None:
    vals = [5_000_000_000.0] * 30
    vols = [1_000_000.0] * 30
    vols[25] = 0.0
    u = compute_point_in_time_universe(_make_bars(vals, vols), min_median_value_idr=1_000_000_000.0, window_days=20)
    assert u["in_liquid_universe"].iloc[24] == True  # noqa: E712
    assert u["in_liquid_universe"].iloc[25] == False  # noqa: E712
