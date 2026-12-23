"""Deterministic, zero-lookahead feature engineering for BEI/IDX daily bars."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from hajarkanan_ml.config import Settings
from hajarkanan_ml.snapshot_export import (
    export_feature_snapshot as _export_feature_snapshot,
)
from hajarkanan_ml.snapshot_export import (
    export_stock_histories,
)

# Fixed ordered feature contract shared by training, ONNX export, golden tests, and Go runtime.
FEATURE_NAMES: list[str] = [
    # Returns (adjusted close)
    "ret_1d",
    "ret_5d",
    "ret_10d",
    "ret_20d",
    "ret_60d",
    # Volatility & intraday bar geometry
    "vol_10d",
    "vol_20d",
    "atr_14_ratio",
    "range_pct",
    "close_loc_in_range",
    "body_ratio",
    # Trend / momentum / levels
    "rsi_14",
    "ma_dist_20",
    "ma_dist_50",
    "ma_dist_200",
    "high_20d_dist",
    "low_20d_dist",
    # Liquidity / activity
    "volume_ratio_20d",
    "value_ratio_20d",
    "value_zscore_20d",
    "log_value_idr",
    # Optional IDX official microstructure features (NaN when unavailable — never fabricated)
    "foreign_net_ratio",
    "foreign_net_5d_ratio",
    "freq_ratio_20d",
    "avg_value_per_freq_log",
    # Cross-sectional / same-day market context (no lookahead)
    "cs_ret_5d_rank",
    "cs_value_ratio_rank",
    "mkt_breadth_ma20",
]


def _safe_div(num: pd.Series, den: pd.Series) -> pd.Series:
    den_clean = den.where(den.abs() > 1e-12, np.nan)
    return num / den_clean


def _rsi_wilder(close: pd.Series, period: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    rs = avg_gain / avg_loss.where(avg_loss > 1e-12, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    rsi = rsi.where(avg_loss > 1e-12, np.where(avg_gain > 1e-12, 100.0, 50.0))
    rsi = rsi.where(avg_gain.notna(), np.nan)
    return rsi


def _compute_symbol_features(g: pd.DataFrame) -> pd.DataFrame:
    df = g.sort_values("date").copy()
    adj = df["adj_close"].astype(float)
    o = df["open"].astype(float)
    h = df["high"].astype(float)
    lo = df["low"].astype(float)
    c = df["close"].astype(float)
    vol = df["volume"].astype(float)
    val = df["value_idr"].astype(float)

    # Returns
    ret_1d = adj.pct_change(1)
    df["ret_1d"] = ret_1d
    df["ret_5d"] = adj.pct_change(5)
    df["ret_10d"] = adj.pct_change(10)
    df["ret_20d"] = adj.pct_change(20)
    df["ret_60d"] = adj.pct_change(60)
    df["change_pct"] = c.pct_change(1) * 100.0

    # Volatility & bar geometry
    df["vol_10d"] = ret_1d.rolling(10, min_periods=10).std()
    df["vol_20d"] = ret_1d.rolling(20, min_periods=20).std()
    prev_c = c.shift(1)
    tr = pd.concat([(h - lo).abs(), (h - prev_c).abs(), (lo - prev_c).abs()], axis=1).max(axis=1)
    atr_14 = tr.ewm(alpha=1.0 / 14.0, min_periods=14, adjust=False).mean()
    df["atr_14_ratio"] = _safe_div(atr_14, c)

    hl = h - lo
    df["range_pct"] = _safe_div(hl, c)
    df["close_loc_in_range"] = _safe_div(c - lo, hl).clip(0.0, 1.0)
    df["body_ratio"] = _safe_div(c - o, hl).clip(-1.0, 1.0)

    # Momentum / trend
    df["rsi_14"] = _rsi_wilder(adj, 14)
    ma20 = adj.rolling(20, min_periods=20).mean()
    ma50 = adj.rolling(50, min_periods=50).mean()
    ma200 = adj.rolling(200, min_periods=100).mean()
    df["ma_dist_20"] = _safe_div(adj - ma20, ma20)
    df["ma_dist_50"] = _safe_div(adj - ma50, ma50)
    df["ma_dist_200"] = _safe_div(adj - ma200, ma200)
    df["_above_ma20"] = np.where(ma20.notna(), (adj > ma20).astype(float), np.nan)

    roll_h20 = h.rolling(20, min_periods=20).max()
    roll_l20 = lo.rolling(20, min_periods=20).min()
    df["high_20d_dist"] = _safe_div(c - roll_h20, roll_h20)
    df["low_20d_dist"] = _safe_div(c - roll_l20, roll_l20)

    # Liquidity / activity
    vol_ma20 = vol.rolling(20, min_periods=20).mean()
    val_ma20 = val.rolling(20, min_periods=20).mean()
    val_std20 = val.rolling(20, min_periods=20).std()
    df["volume_ratio_20d"] = _safe_div(vol, vol_ma20)
    df["value_ratio_20d"] = _safe_div(val, val_ma20)
    df["value_zscore_20d"] = _safe_div(val - val_ma20, val_std20)
    df["log_value_idr"] = np.log1p(val.clip(lower=0.0))

    # Foreign flow & frequency (strictly NaN when unavailable — never fabricated)
    if "foreign_available" in df.columns:
        f_net = df["foreign_net"].where(df["foreign_available"].astype(bool), np.nan).astype(float)
    else:
        f_net = pd.Series(np.nan, index=df.index, dtype=float)
    df["foreign_net_ratio"] = _safe_div(f_net, vol)
    df["foreign_net_5d_ratio"] = _safe_div(f_net.rolling(5, min_periods=5).sum(), vol.rolling(5, min_periods=5).sum())

    if "frequency_available" in df.columns:
        freq = df["frequency"].where(df["frequency_available"].astype(bool), np.nan).astype(float)
    else:
        freq = pd.Series(np.nan, index=df.index, dtype=float)
    df["freq_ratio_20d"] = _safe_div(freq, freq.rolling(20, min_periods=20).mean())
    avg_val_per_freq = _safe_div(val, freq)
    df["avg_value_per_freq_log"] = np.where(
        avg_val_per_freq.notna() & (avg_val_per_freq >= 0),
        np.log1p(avg_val_per_freq.clip(lower=0.0)),
        np.nan,
    )
    return df


def build_features(annotated_bars: pd.DataFrame) -> pd.DataFrame:
    """Compute all deterministic features across symbols and dates."""
    if annotated_bars.empty:
        out = annotated_bars.copy()
        for col in FEATURE_NAMES:
            out[col] = pd.Series(dtype=float)
        return out

    groups = [_compute_symbol_features(g) for _, g in annotated_bars.groupby("symbol", sort=True)]
    df = pd.concat(groups, ignore_index=True)

    df["cs_ret_5d_rank"] = df.groupby("date")["ret_5d"].rank(pct=True)
    df["cs_value_ratio_rank"] = df.groupby("date")["value_ratio_20d"].rank(pct=True)
    df["mkt_breadth_ma20"] = df.groupby("date")["_above_ma20"].transform("mean")
    df = df.drop(columns=["_above_ma20"])

    for col in FEATURE_NAMES:
        vals = pd.to_numeric(df[col], errors="coerce")
        df[col] = vals.where(np.isfinite(vals), np.nan)

    return df.sort_values(["symbol", "date"]).reset_index(drop=True)


def export_feature_snapshot(
    features_df: pd.DataFrame,
    settings: Settings,
    *,
    snapshot_days: int | None = None,
) -> dict[str, Any]:
    """Export `data/export/feature_snapshot.json` using the fixed `FEATURE_NAMES` order."""
    return _export_feature_snapshot(features_df, settings, FEATURE_NAMES, snapshot_days=snapshot_days)


__all__ = ["FEATURE_NAMES", "build_features", "export_feature_snapshot", "export_stock_histories"]
