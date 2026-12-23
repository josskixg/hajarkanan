"""Strictly causal IHSG, LQ45, and IDX30 regime and relative-strength features."""

from __future__ import annotations

import numpy as np
import pandas as pd

IHSG_FEATURE_NAMES: list[str] = [
    "ihsg_ret_1",
    "ihsg_ret_4",
    "ihsg_ret_8",
    "ihsg_ret_20",
    "ihsg_ma_dist_20",
    "ihsg_ma_dist_60",
    "ihsg_vol_20",
    "ihsg_drawdown_40",
    "ihsg_trend_up",
    "lq45_ret_4",
    "lq45_vs_ihsg_4",
    "idx30_vs_ihsg_4",
    "rs_vs_ihsg_1",
    "rs_vs_ihsg_4",
    "rs_vs_ihsg_8",
    "rs_vs_ihsg_20",
    "beta_ihsg_40",
    "alpha_ihsg_8",
]


def build_index_regime_table(indices_df: pd.DataFrame, *, key_col: str = "ts_utc") -> pd.DataFrame:
    """Compute causal market-index regime table indexed by `key_col` (`ts_utc` or `date`)."""
    cols = [c for c in IHSG_FEATURE_NAMES if c.startswith(("ihsg_", "lq45_", "idx30_"))]
    if indices_df.empty:
        return pd.DataFrame(columns=[key_col, *cols])

    piv = (
        indices_df.sort_values(["symbol", key_col])
        .pivot_table(index=key_col, columns="symbol", values="close", aggfunc="last")
        .sort_index()
    )
    if "IHSG" not in piv.columns:
        return pd.DataFrame(columns=[key_col, *cols])

    ihsg = piv["IHSG"].astype(float).ffill()
    ret1 = ihsg.pct_change(1)
    out = pd.DataFrame({key_col: piv.index})
    out["ihsg_ret_1"] = ret1.to_numpy()
    out["ihsg_ret_4"] = ihsg.pct_change(4).to_numpy()
    out["ihsg_ret_8"] = ihsg.pct_change(8).to_numpy()
    out["ihsg_ret_20"] = ihsg.pct_change(20).to_numpy()

    ma20 = ihsg.rolling(20, min_periods=10).mean()
    ma60 = ihsg.rolling(60, min_periods=20).mean()
    hi40 = ihsg.rolling(40, min_periods=15).max()
    out["ihsg_ma_dist_20"] = (ihsg / ma20 - 1.0).to_numpy()
    out["ihsg_ma_dist_60"] = (ihsg / ma60 - 1.0).to_numpy()
    out["ihsg_vol_20"] = ret1.rolling(20, min_periods=10).std().to_numpy()
    out["ihsg_drawdown_40"] = (ihsg / hi40 - 1.0).to_numpy()
    out["ihsg_trend_up"] = ((ihsg > ma20) & (ma20 > ma60)).astype(float).to_numpy()

    if "LQ45" in piv.columns:
        lq = piv["LQ45"].astype(float).ffill()
        lq4 = lq.pct_change(4)
        out["lq45_ret_4"] = lq4.to_numpy()
        out["lq45_vs_ihsg_4"] = (lq4 - ihsg.pct_change(4)).to_numpy()
    else:
        out["lq45_ret_4"] = np.nan
        out["lq45_vs_ihsg_4"] = np.nan

    if "IDX30" in piv.columns:
        i30 = piv["IDX30"].astype(float).ffill()
        out["idx30_vs_ihsg_4"] = (i30.pct_change(4) - ihsg.pct_change(4)).to_numpy()
    else:
        out["idx30_vs_ihsg_4"] = np.nan

    return out


def merge_ihsg_features(
    panel: pd.DataFrame,
    indices_df: pd.DataFrame,
    *,
    key_col: str = "ts_utc",
    ret_cols: tuple[str, str, str, str] = ("ret_1b", "ret_4b", "ret_8b", "ret_16b"),
) -> pd.DataFrame:
    """Join causal IHSG/LQ45/IDX30 regime features and compute RS, beta, and alpha."""
    if panel.empty:
        out = panel.copy()
        for c in IHSG_FEATURE_NAMES:
            out[c] = pd.Series(dtype=np.float32)
        return out

    regime = build_index_regime_table(indices_df, key_col=key_col)
    if regime.empty:
        out = panel.copy()
        for c in IHSG_FEATURE_NAMES:
            out[c] = np.nan
        return out

    work = panel.sort_values(["symbol", key_col]).copy()
    if key_col == "ts_utc":
        work = pd.merge_asof(
            work.sort_values(key_col),
            regime.sort_values(key_col),
            on=key_col,
            direction="backward",
        )
    else:
        work = work.merge(regime, on=key_col, how="left")

    work = work.sort_values(["symbol", key_col]).reset_index(drop=True)
    r1, r4, r8, r20 = ret_cols
    work["rs_vs_ihsg_1"] = work[r1] - work["ihsg_ret_1"]
    work["rs_vs_ihsg_4"] = work[r4] - work["ihsg_ret_4"]
    work["rs_vs_ihsg_8"] = work[r8] - work["ihsg_ret_8"]
    work["rs_vs_ihsg_20"] = work[r20] - work["ihsg_ret_20"]

    # Causal rolling beta against IHSG per symbol (vectorized covariance / variance).
    s_ret = pd.to_numeric(work[r1], errors="coerce")
    m_ret = pd.to_numeric(work["ihsg_ret_1"], errors="coerce")
    prod = (s_ret * m_ret).groupby(work["symbol"], sort=False).transform(
        lambda s: s.rolling(40, min_periods=20).mean()
    )
    mean_s = s_ret.groupby(work["symbol"], sort=False).transform(
        lambda s: s.rolling(40, min_periods=20).mean()
    )
    mean_m = m_ret.groupby(work["symbol"], sort=False).transform(
        lambda s: s.rolling(40, min_periods=20).mean()
    )
    var_m = m_ret.groupby(work["symbol"], sort=False).transform(
        lambda s: s.rolling(40, min_periods=20).var()
    )
    beta = ((prod - mean_s * mean_m) / var_m.replace(0.0, np.nan)).clip(-3.0, 5.0)
    work["beta_ihsg_40"] = beta
    work["alpha_ihsg_8"] = work[r8] - beta.fillna(1.0) * work["ihsg_ret_8"]

    for col in IHSG_FEATURE_NAMES:
        work[col] = pd.to_numeric(work[col], errors="coerce").replace(
            [np.inf, -np.inf], np.nan
        )
    return work
