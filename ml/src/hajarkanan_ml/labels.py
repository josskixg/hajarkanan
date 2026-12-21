"""Multi-target forward labels for supervised ML and ranking.

Warning: Labels intentionally peek `horizon` trading days ahead and MUST ONLY be
used for training targets and purged walk-forward evaluation — never as features.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def compute_triple_barrier_labels(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    *,
    horizon: int = 5,
    pt_pct: float = 0.05,
    sl_pct: float = 0.03,
) -> pd.Series:
    """Pure triple-barrier label helper for one sorted symbol series.

    Returns:
        +1.0 if upper barrier (take-profit) is touched before lower barrier within `horizon` bars.
        -1.0 if lower barrier (stop-loss) is touched first.
         0.0 if neither barrier is touched before the vertical time barrier.
         NaN if insufficient future bars exist.
    """
    h = high.to_numpy(dtype=float)
    lo = low.to_numpy(dtype=float)
    c = close.to_numpy(dtype=float)
    n = len(c)
    out = np.full(n, np.nan, dtype=float)

    for i in range(n - horizon):
        entry = c[i]
        if not np.isfinite(entry) or entry <= 0:
            continue
        upper = entry * (1.0 + pt_pct)
        lower = entry * (1.0 - sl_pct)
        label = 0.0
        for step in range(1, horizon + 1):
            hi_s = h[i + step]
            lo_s = lo[i + step]
            hit_up = np.isfinite(hi_s) and hi_s >= upper
            hit_dn = np.isfinite(lo_s) and lo_s <= lower
            if hit_up and hit_dn:
                # Conservative tie-break when both barriers occur in the same daily bar.
                label = -1.0
                break
            if hit_up:
                label = 1.0
                break
            if hit_dn:
                label = -1.0
                break
        out[i] = label

    return pd.Series(out, index=close.index, dtype=float)


def add_forward_labels(
    df: pd.DataFrame,
    *,
    horizon: int = 5,
    breakout_threshold: float = 0.05,
    pt_pct: float = 0.05,
    sl_pct: float = 0.03,
) -> pd.DataFrame:
    """Append forward return, breakout classification, excess return, and triple-barrier labels."""
    if df.empty:
        return df.copy()

    parts = []
    for _, g in df.groupby("symbol", sort=True):
        s = g.sort_values("date").copy()
        adj = s["adj_close"].astype(float)
        fwd_ret = adj.shift(-horizon) / adj - 1.0
        s[f"fwd_ret_{horizon}d"] = fwd_ret
        s[f"label_breakout_{horizon}d"] = np.where(
            fwd_ret.notna(),
            (fwd_ret >= breakout_threshold).astype(float),
            np.nan,
        )
        # Scale high/low consistently with adj_close when computing triple-barrier.
        adj_factor = np.where(s["close"].astype(float) > 0, adj / s["close"].astype(float), 1.0)
        s[f"label_tb_{horizon}d"] = compute_triple_barrier_labels(
            s["high"].astype(float) * adj_factor,
            s["low"].astype(float) * adj_factor,
            adj,
            horizon=horizon,
            pt_pct=pt_pct,
            sl_pct=sl_pct,
        )
        parts.append(s)

    out = pd.concat(parts, ignore_index=True)

    # Cross-sectional excess forward return relative to same-date liquid universe average.
    ret_col = f"fwd_ret_{horizon}d"
    if "in_liquid_universe" in out.columns:
        liq_ret = out[ret_col].where(out["in_liquid_universe"].astype(bool), np.nan)
    else:
        liq_ret = out[ret_col]
    mean_by_date = liq_ret.groupby(out["date"]).transform("mean")
    out[f"label_excess_ret_{horizon}d"] = out[ret_col] - mean_by_date

    return out.sort_values(["symbol", "date"]).reset_index(drop=True)
