"""Standalone 1H feature engineering with 4H/1D context for Colab training."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

FEATURE_NAMES_1H = [
    "ret_1b",
    "ret_2b",
    "ret_4b",
    "ret_8b",
    "ret_16b",
    "ret_40b",
    "vol_8b",
    "vol_24b",
    "vol_regime",
    "atr_14_ratio",
    "range_pct",
    "close_loc",
    "body_ratio",
    "gap_open",
    "rsi_14",
    "ma_dist_8",
    "ma_dist_24",
    "ma_dist_80",
    "high_24b_dist",
    "low_24b_dist",
    "vol_ratio_24b",
    "val_ratio_24b",
    "val_z_24b",
    "log_val_idr",
    "hour_sin",
    "hour_cos",
    "is_session2",
    "ctx_4h_ret_1",
    "ctx_4h_ret_4",
    "ctx_4h_ma_dist_10",
    "ctx_1d_ret_1",
    "ctx_1d_ret_5",
    "ctx_1d_ma_dist_20",
    "ctx_1d_foreign_net_ratio",
    "ctx_1d_freq_ratio_20d",
    "ctx_1d_val_ratio_20d",
    "ctx_1d_vol_20d",
    "cs_ret_8b_rank",
    "cs_val_ratio_rank",
    "cs_vol_rank",
    "mkt_ret_8b",
    "mkt_breadth",
]


def _rsi(close: pd.Series, window: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = gain.ewm(alpha=1.0 / window, min_periods=window, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / window, min_periods=window, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    return 100.0 - (100.0 / (1.0 + rs))


def _flag(df: pd.DataFrame, col: str) -> pd.Series:
    if col in df.columns:
        return df[col].astype(bool)
    return pd.Series(True, index=df.index)


def _build_4h_ctx(df_4h: pd.DataFrame) -> pd.DataFrame:
    if df_4h.empty:
        return pd.DataFrame()
    w = df_4h.sort_values(["symbol", "ts_utc"]).copy()
    g = w.groupby("symbol", sort=False)
    w["ctx_4h_ret_1"] = g["close"].pct_change(1)
    w["ctx_4h_ret_4"] = g["close"].pct_change(4)
    ma10 = g["close"].transform(lambda s: s.rolling(10, min_periods=5).mean())
    w["ctx_4h_ma_dist_10"] = (w["close"] / ma10) - 1.0
    cols = ["ctx_4h_ret_1", "ctx_4h_ret_4", "ctx_4h_ma_dist_10"]
    # Shift one completed 4H bar so 1H rows never peek at the in-progress bar.
    w[cols] = g[cols].shift(1)
    return w[["symbol", "ts_utc", *cols]].sort_values("ts_utc")


def _build_1d_ctx(df_1d: pd.DataFrame) -> pd.DataFrame:
    if df_1d.empty:
        return pd.DataFrame()
    w = df_1d.sort_values(["symbol", "date"]).copy()
    price = w["adj_close"] if "adj_close" in w.columns else w["close"]
    w["ctx_1d_ret_1"] = price.groupby(w["symbol"]).pct_change(1)
    w["ctx_1d_ret_5"] = price.groupby(w["symbol"]).pct_change(5)
    ma20 = price.groupby(w["symbol"]).transform(
        lambda s: s.rolling(20, min_periods=10).mean()
    )
    w["ctx_1d_ma_dist_20"] = (price / ma20) - 1.0
    w["ctx_1d_vol_20d"] = (
        w["ctx_1d_ret_1"]
        .groupby(w["symbol"])
        .transform(lambda s: s.rolling(20, min_periods=10).std())
    )
    vol = w["volume"].replace(0.0, np.nan)
    w["ctx_1d_foreign_net_ratio"] = (
        w["foreign_net"].where(_flag(w, "foreign_available")) / vol
    )
    freq = w["frequency"].where(_flag(w, "frequency_available"))
    w["ctx_1d_freq_ratio_20d"] = freq / freq.groupby(w["symbol"]).transform(
        lambda s: s.rolling(20, min_periods=10).mean()
    )
    val_ma = (
        w["value_idr"]
        .groupby(w["symbol"])
        .transform(lambda s: s.rolling(20, min_periods=10).mean())
    )
    w["ctx_1d_val_ratio_20d"] = w["value_idr"] / val_ma
    cols = [c for c in FEATURE_NAMES_1H if c.startswith("ctx_1d_")]
    # Shift one completed trading day: today's 1H bars only know yesterday's row.
    w[cols] = w.groupby("symbol", sort=False)[cols].shift(1)
    return w[["symbol", "date", *cols]]


def build_features_and_labels(
    df_1h: pd.DataFrame,
    df_4h: pd.DataFrame,
    df_1d: pd.DataFrame,
    horizon: int,
    breakout_thr: float,
) -> pd.DataFrame:
    w = df_1h.sort_values(["symbol", "ts_utc"]).copy()
    w = w[w["close"] > 0].reset_index(drop=True)
    g = w.groupby("symbol", sort=False)
    w["ret_1b"] = g["close"].pct_change(1)
    for n in (2, 4, 8, 16, 40):
        w[f"ret_{n}b"] = g["close"].pct_change(n)
    g = w.groupby("symbol", sort=False)
    w["vol_8b"] = g["ret_1b"].transform(lambda s: s.rolling(8, min_periods=4).std())
    w["vol_24b"] = g["ret_1b"].transform(lambda s: s.rolling(24, min_periods=12).std())
    w["vol_regime"] = w["vol_8b"] / w["vol_24b"].replace(0.0, np.nan)

    rng = (w["high"] - w["low"]).replace(0.0, np.nan)
    w["range_pct"] = (w["high"] - w["low"]) / w["close"]
    w["close_loc"] = ((w["close"] - w["low"]) / rng).fillna(0.5)
    w["body_ratio"] = ((w["close"] - w["open"]) / rng).fillna(0.0)
    prev_close = g["close"].shift(1)
    w["gap_open"] = w["open"] / prev_close - 1.0
    tr = pd.concat(
        [
            (w["high"] - w["low"]).abs(),
            (w["high"] - prev_close).abs(),
            (w["low"] - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    atr = tr.groupby(w["symbol"]).transform(
        lambda s: s.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    )
    w["atr_14_ratio"] = atr / w["close"]
    w["rsi_14"] = g["close"].transform(lambda s: _rsi(s, 14))

    for n in (8, 24, 80):
        ma = g["close"].transform(
            lambda s: s.rolling(n, min_periods=max(4, n // 2)).mean()
        )
        w[f"ma_dist_{n}"] = (w["close"] / ma) - 1.0
    hi24 = g["high"].transform(lambda s: s.rolling(24, min_periods=12).max())
    lo24 = g["low"].transform(lambda s: s.rolling(24, min_periods=12).min())
    w["high_24b_dist"] = (w["close"] / hi24) - 1.0
    w["low_24b_dist"] = (w["close"] / lo24) - 1.0

    vol_ma = g["volume"].transform(lambda s: s.rolling(24, min_periods=12).mean())
    val_ma = g["value_idr"].transform(lambda s: s.rolling(24, min_periods=12).mean())
    val_sd = g["value_idr"].transform(lambda s: s.rolling(24, min_periods=12).std())
    w["vol_ratio_24b"] = w["volume"] / vol_ma.replace(0.0, np.nan)
    w["val_ratio_24b"] = w["value_idr"] / val_ma.replace(0.0, np.nan)
    w["val_z_24b"] = (w["value_idr"] - val_ma) / val_sd.replace(0.0, np.nan)
    w["log_val_idr"] = np.log1p(w["value_idr"].clip(lower=0.0))

    hours = w["dt_wib"].str.slice(11, 13).astype(float)
    w["hour_sin"] = np.sin(2.0 * math.pi * hours / 24.0)
    w["hour_cos"] = np.cos(2.0 * math.pi * hours / 24.0)
    w["is_session2"] = (hours >= 13.0).astype(float)

    ctx4 = _build_4h_ctx(df_4h)
    ctx4_cols = ["ctx_4h_ret_1", "ctx_4h_ret_4", "ctx_4h_ma_dist_10"]
    if ctx4.empty:
        w[ctx4_cols] = np.nan
    else:
        w = pd.merge_asof(
            w.sort_values("ts_utc"),
            ctx4,
            on="ts_utc",
            by="symbol",
            direction="backward",
        )
    ctx1 = _build_1d_ctx(df_1d)
    ctx1_cols = [c for c in FEATURE_NAMES_1H if c.startswith("ctx_1d_")]
    if ctx1.empty:
        w[ctx1_cols] = np.nan
    else:
        w = w.merge(ctx1, on=["symbol", "date"], how="left")

    w = w.sort_values(["symbol", "ts_utc"]).reset_index(drop=True)
    w["cs_ret_8b_rank"] = w.groupby("ts_utc")["ret_8b"].rank(pct=True)
    w["cs_val_ratio_rank"] = w.groupby("ts_utc")["val_ratio_24b"].rank(pct=True)
    w["cs_vol_rank"] = w.groupby("ts_utc")["vol_24b"].rank(pct=True)
    w["mkt_ret_8b"] = w.groupby("ts_utc")["ret_8b"].transform("median")
    w["mkt_breadth"] = (w["ret_1b"] > 0).groupby(w["ts_utc"]).transform("mean")

    # Next-bar-open entry, exit `horizon` bars later: labels mirror the simulator.
    entry_open = w.groupby("symbol")["open"].shift(-1)
    exit_open = w.groupby("symbol")["open"].shift(-(horizon + 1))
    w["fwd_exec_ret"] = exit_open / entry_open - 1.0
    w["exec_value_idr"] = w.groupby("symbol")["value_idr"].shift(-1)
    w["label_breakout"] = np.where(
        w["fwd_exec_ret"].notna(),
        (w["fwd_exec_ret"] >= breakout_thr).astype(float),
        np.nan,
    )
    w["label_excess_ret"] = w["fwd_exec_ret"] - w.groupby("ts_utc")[
        "fwd_exec_ret"
    ].transform("median")

    for col in FEATURE_NAMES_1H:
        w[col] = pd.to_numeric(w[col], errors="coerce").replace(
            [np.inf, -np.inf], np.nan
        )
    return w
