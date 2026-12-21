"""Tests for realistic BEI portfolio backtester."""

import pandas as pd

from hajarkanan_ml.backtest import BacktestConfig, run_backtest
from hajarkanan_ml.idx_rules import DEFAULT_BUY_FEE, DEFAULT_SELL_FEE


def _flat_bars(n_days: int = 15, close: float = 1000.0) -> pd.DataFrame:
    dates = pd.bdate_range("2025-02-03", periods=n_days).strftime("%Y-%m-%d")
    rows = []
    for d in dates:
        rows.append(
            {
                "date": d,
                "symbol": "BBCA",
                "high": close,
                "low": close,
                "close": close,
                "adj_close": close,
                "volume": 10_000_000.0,
                "is_suspended": False,
                "in_liquid_universe": True,
                "score": 1.0,
            }
        )
    return pd.DataFrame(rows)


def test_backtest_charges_buy_fee_on_flat_price() -> None:
    df = _flat_bars(10, close=1000.0)
    res = run_backtest(
        df,
        score_col="score",
        cfg=BacktestConfig(initial_capital_idr=10_000_000.0, top_k=1, rebalance_every_days=5),
    )
    # Buying flat asset incurs buy fee, so equity must be slightly below 1.0.
    assert res["trades"] == 1
    assert res["total_return"] < 0.0
    assert res["total_return"] > -(DEFAULT_BUY_FEE + DEFAULT_SELL_FEE)


def test_backtest_skips_suspended_and_locked_ara() -> None:
    dates = pd.bdate_range("2025-03-03", periods=5).strftime("%Y-%m-%d")
    rows = [
        # Day 0: valid signal day
        {"date": dates[0], "symbol": "AAAA", "high": 1000.0, "low": 1000.0, "close": 1000.0, "adj_close": 1000.0, "volume": 1e6, "is_suspended": False, "in_liquid_universe": True, "score": 0.9},
        # Day 1: locked ARA (1250, low=1250) -> buy must be skipped
        {"date": dates[1], "symbol": "AAAA", "high": 1250.0, "low": 1250.0, "close": 1250.0, "adj_close": 1250.0, "volume": 1e6, "is_suspended": False, "in_liquid_universe": True, "score": 0.9},
        # Day 2: suspended
        {"date": dates[2], "symbol": "AAAA", "high": 1250.0, "low": 1250.0, "close": 1250.0, "adj_close": 1250.0, "volume": 0.0, "is_suspended": True, "in_liquid_universe": False, "score": 0.9},
        # Day 3: normal
        {"date": dates[3], "symbol": "AAAA", "high": 1200.0, "low": 1180.0, "close": 1190.0, "adj_close": 1190.0, "volume": 1e6, "is_suspended": False, "in_liquid_universe": True, "score": 0.9},
        {"date": dates[4], "symbol": "AAAA", "high": 1200.0, "low": 1180.0, "close": 1190.0, "adj_close": 1190.0, "volume": 1e6, "is_suspended": False, "in_liquid_universe": True, "score": 0.9},
    ]
    res = run_backtest(
        pd.DataFrame(rows),
        score_col="score",
        cfg=BacktestConfig(initial_capital_idr=10_000_000.0, top_k=1, rebalance_every_days=1),
    )
    assert res["skipped_ara"] == 1
    assert res["skipped_suspended"] == 1
    assert res["trades"] == 1
