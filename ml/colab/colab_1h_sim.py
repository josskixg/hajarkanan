"""Purged time-series splits and a fixed-capital top-k simulator for Colab."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

BUY_FEE = 0.0015
SELL_FEE = 0.0025
SLIPPAGE = 0.001
CAPITAL_IDR = 1_000_000_000.0
MAX_PARTICIPATION = 0.10
ROUND_TRIP_COST = BUY_FEE + SELL_FEE + 2 * SLIPPAGE


def purged_splits(
    unique_ts: np.ndarray, n_folds: int, purge: int, embargo: int
) -> list[tuple[np.ndarray, np.ndarray]]:
    n = len(unique_ts)
    min_train = max(int(n * 0.40), purge + embargo + 20)
    fold_len = (n - min_train) // n_folds
    if fold_len < 10:
        raise ValueError(f"Not enough timestamps ({n}) for {n_folds} purged folds.")
    splits = []
    for k in range(n_folds):
        t_start = min_train + k * fold_len
        t_end = n if k == n_folds - 1 else t_start + fold_len
        train_end = t_start - purge - embargo
        if train_end <= 10:
            continue
        splits.append((unique_ts[:train_end], unique_ts[t_start:t_end]))
    return splits


def simulate_topk_fee_adjusted(
    df_oos: pd.DataFrame,
    score_col: str,
    horizon: int,
    top_k: int = 5,
    capital: float = CAPITAL_IDR,
    participation: float = MAX_PARTICIPATION,
) -> dict[str, Any]:
    """Fixed-capital, non-overlapping top-k simulation.

    Entries fill at the next bar open (the labels already use that fill), exits
    come `horizon` bars later, each position is capped at `participation` of the
    entry bar's traded value, and fees plus two-sided slippage are deducted.
    """
    empty = {
        "total_return": 0.0,
        "sharpe": 0.0,
        "max_drawdown": 0.0,
        "win_rate": 0.0,
        "trades": 0,
        "avg_exposure": 0.0,
    }
    if df_oos.empty:
        return empty
    ts_list = np.sort(df_oos["ts_utc"].unique())[:: max(1, horizon)]
    sub = df_oos[df_oos["ts_utc"].isin(ts_list)].dropna(
        subset=[score_col, "fwd_exec_ret"]
    )
    if sub.empty:
        return empty

    period_rets, exposures = [], []
    wins = trades = 0
    for _, grp in sub.groupby("ts_utc", sort=True):
        picks = grp.nlargest(min(top_k, len(grp)), score_col)
        weights = np.minimum(
            1.0 / top_k,
            participation
            * picks["exec_value_idr"].fillna(0.0).to_numpy(dtype=float)
            / capital,
        )
        net = picks["fwd_exec_ret"].to_numpy(dtype=float) - ROUND_TRIP_COST
        period_rets.append(float(np.sum(weights * net)))
        exposures.append(float(np.sum(weights)))
        wins += int(np.sum(net > 0))
        trades += len(net)

    arr = np.array(period_rets, dtype=float)
    eq = np.cumprod(1.0 + np.clip(arr, -0.95, 2.0))
    peak = np.maximum.accumulate(eq)
    mdd = float(np.min((eq - peak) / peak)) if len(eq) else 0.0
    periods_per_yr = 252.0 * 7.0 / max(1, horizon)
    sd = float(np.std(arr, ddof=1)) if len(arr) > 1 else 0.0
    sharpe = (
        float((np.mean(arr) / sd) * math.sqrt(periods_per_yr)) if sd > 1e-12 else 0.0
    )
    return {
        "total_return": round(float(eq[-1] - 1.0), 6),
        "sharpe": round(sharpe, 4),
        "max_drawdown": round(mdd, 6),
        "win_rate": round(wins / trades, 4) if trades else 0.0,
        "trades": int(trades),
        "avg_exposure": round(float(np.mean(exposures)), 4) if exposures else 0.0,
    }
