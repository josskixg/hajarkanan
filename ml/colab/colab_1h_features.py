"""Standalone 1H feature engineering with 4H/1D context and volatility-aware labels."""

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
    "ret_1b_vol_adj",
    "vol_8b",
    "vol_24b",
    "vol_regime",
    "atr_14_ratio",
    "range_pct",
    "close_loc",
    "body_ratio",
    "gap_open",
    "rsi_14",
    "rsi_slope_4b",
    "macd_hist_norm",
    "bb_pos",
    "bb_width",
    "vwap_dist",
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
    "ctx_1d_foreign_5d_ratio",
    "ctx_1d_freq_ratio_20d",
    "ctx_1d_val_ratio_20d",
    "ctx_1d_smart_money_log",
    "ctx_1d_vol_20d",
    "mtf_trend_align",
    "cs_ret_1b_rank",
    "cs_ret_8b_rank",
    "cs_val_ratio_rank",
    "cs_vol_rank",
    "cs_rsi_rank",
    "rs_vs_mkt_8b",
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
    gp = price.groupby(w["symbol"])
    w["ctx_1d_ret_1"] = gp.pct_change(1)
    w["ctx_1d_ret_5"] = gp.pct_change(5)
    ma20 = gp.transform(lambda s: s.rolling(20, min_periods=10).mean())
    w["ctx_1d_ma_dist_20"] = (price / ma20) - 1.0
    w["ctx_1d_vol_20d"] = (
        w["ctx_1d_ret_1"]
        .groupby(w["symbol"])
        .transform(lambda s: s.rolling(20, min_periods=10).std())
    )
    vol = w["volume"].replace(0.0, np.nan)
    fnet = w["foreign_net"].where(_flag(w, "foreign_available"))
    w["ctx_1d_foreign_net_ratio"] = fnet / vol
    fnet_5 = fnet.groupby(w["symbol"]).transform(lambda s: s.rolling(5, min_periods=3).sum())
    vol_5 = w["volume"].groupby(w["symbol"]).transform(lambda s: s.rolling(5, min_periods=3).sum())
    w["ctx_1d_foreign_5d_ratio"] = fnet_5 / vol_5.replace(0.0, np.nan)

    freq = w["frequency"].where(_flag(w, "frequency_available"))
    w["ctx_1d_freq_ratio_20d"] = freq / freq.groupby(w["symbol"]).transform(
        lambda s: s.rolling(20, min_periods=10).mean()
    )
    avg_val_per_freq = w["value_idr"] / freq.replace(0.0, np.nan)
    w["ctx_1d_smart_money_log"] = np.log1p(avg_val_per_freq.clip(lower=0.0))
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


def _compute_triple_barrier_1h(
    df: pd.DataFrame,
    horizon: int,
    pt_mult: float,
    sl_mult: float,
    drop_neutral: bool = True,
) -> tuple[np.ndarray, np.ndarray]:
    """Compute causal-entry (t+1 open) ATR-scaled triple-barrier labels and realized returns.

    Returns (label_array, exit_ret_array) where label is 1.0 (TP hit first),
    0.0 (SL hit first or timeout when drop_neutral=False), or NaN.
    """
    n = len(df)
    labels = np.full(n, np.nan, dtype=float)
    exit_rets = np.full(n, np.nan, dtype=float)
    sym_codes = df["symbol"].to_numpy()
    opens = df["open"].to_numpy(dtype=float)
    highs = df["high"].to_numpy(dtype=float)
    lows = df["low"].to_numpy(dtype=float)
    atr_ratios = df["atr_14_ratio"].to_numpy(dtype=float)

    start = 0
    while start < n:
        sym = sym_codes[start]
        end = start + 1
        while end < n and sym_codes[end] == sym:
            end += 1
        for i in range(start, end - horizon - 1):
            entry = opens[i + 1]
            ar = atr_ratios[i]
            if not (np.isfinite(entry) and entry > 0 and np.isfinite(ar) and ar > 0):
                continue
            scale = max(ar, 0.005) * math.sqrt(max(1, horizon) / 4.0)
            upper = entry * (1.0 + pt_mult * scale)
            lower = entry * (1.0 - sl_mult * scale)
            hit_label = np.nan if drop_neutral else 0.0
            exit_px = opens[i + horizon + 1]
            for step in range(1, horizon + 1):
                j = i + step
                hit_up = highs[j] >= upper
                hit_dn = lows[j] <= lower
                if hit_up and hit_dn:
                    hit_label = 0.0
                    exit_px = lower
                    break
                if hit_dn:
                    hit_label = 0.0
                    exit_px = lower
                    break
                if hit_up:
                    hit_label = 1.0
                    exit_px = upper
                    break
            labels[i] = hit_label
            if np.isfinite(exit_px) and exit_px > 0:
                exit_rets[i] = exit_px / entry - 1.0
        start = end
    return labels, exit_rets


def build_features_and_labels(
    df_1h: pd.DataFrame,
    df_4h: pd.DataFrame,
    df_1d: pd.DataFrame,
    horizon: int,
    breakout_thr: float,
    *,
    label_mode: str = "fixed",
    pt_mult: float = 1.5,
    sl_mult: float = 1.0,
    round_trip_cost: float = 0.006,
    drop_tb_neutral: bool = True,
) -> pd.DataFrame:
    """Build strictly causal 1H (+4H/1D context) features and selectable forward labels."""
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
    w["ret_1b_vol_adj"] = w["ret_1b"] / w["vol_24b"].replace(0.0, np.nan)

    rng = (w["high"] - w["low"]).replace(0.0, np.nan)
    w["range_pct"] = (w["high"] - w["low"]) / w["close"]
    w["close_loc"] = ((w["close"] - w["low"]) / rng).fillna(0.5)
    w["body_ratio"] = ((w["close"] - w["open"]) / rng).fillna(0.0)
    prev_close = g["close"].shift(1)
    w["prev_close_1h"] = prev_close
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
    w["rsi_slope_4b"] = w["rsi_14"] - w.groupby("symbol", sort=False)["rsi_14"].shift(4)

    ema12 = g["close"].transform(lambda s: s.ewm(span=12, min_periods=12, adjust=False).mean())
    ema26 = g["close"].transform(lambda s: s.ewm(span=26, min_periods=20, adjust=False).mean())
    macd = ema12 - ema26
    macd_sig = macd.groupby(w["symbol"]).transform(
        lambda s: s.ewm(span=9, min_periods=6, adjust=False).mean()
    )
    w["macd_hist_norm"] = (macd - macd_sig) / w["close"]

    bb_ma = g["close"].transform(lambda s: s.rolling(20, min_periods=10).mean())
    bb_sd = g["close"].transform(lambda s: s.rolling(20, min_periods=10).std())
    w["bb_width"] = (2.0 * bb_sd) / bb_ma.replace(0.0, np.nan)
    w["bb_pos"] = (w["close"] - (bb_ma - 2.0 * bb_sd)) / (4.0 * bb_sd).replace(0.0, np.nan)

    # Intraday cumulative VWAP proxy per (symbol, date) -- strictly causal.
    pv = (w["close"] * w["volume"]).groupby([w["symbol"], w["date"]], sort=False).cumsum()
    cv = w["volume"].groupby([w["symbol"], w["date"]], sort=False).cumsum().replace(0.0, np.nan)
    w["vwap_dist"] = w["close"] / (pv / cv) - 1.0

    for n in (8, 24, 80):
        min_p = max(4, n // 2)
        ma = g["close"].transform(
            lambda s, win=n, mp=min_p: s.rolling(win, min_periods=mp).mean()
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
            w.sort_values("ts_utc"), ctx4, on="ts_utc", by="symbol", direction="backward"
        )
    ctx1 = _build_1d_ctx(df_1d)
    ctx1_cols = [c for c in FEATURE_NAMES_1H if c.startswith("ctx_1d_")]
    if ctx1.empty:
        w[ctx1_cols] = np.nan
    else:
        w = w.merge(ctx1, on=["symbol", "date"], how="left")

    w = w.sort_values(["symbol", "ts_utc"]).reset_index(drop=True)
    w["mtf_trend_align"] = (
        (w["ma_dist_24"] > 0).astype(float)
        + (w["ctx_4h_ma_dist_10"] > 0).astype(float)
        + (w["ctx_1d_ma_dist_20"] > 0).astype(float)
    ) / 3.0

    w["cs_ret_1b_rank"] = w.groupby("ts_utc")["ret_1b"].rank(pct=True)
    w["cs_ret_8b_rank"] = w.groupby("ts_utc")["ret_8b"].rank(pct=True)
    w["cs_val_ratio_rank"] = w.groupby("ts_utc")["val_ratio_24b"].rank(pct=True)
    w["cs_vol_rank"] = w.groupby("ts_utc")["vol_24b"].rank(pct=True)
    w["cs_rsi_rank"] = w.groupby("ts_utc")["rsi_14"].rank(pct=True)
    w["mkt_ret_8b"] = w.groupby("ts_utc")["ret_8b"].transform("median")
    w["rs_vs_mkt_8b"] = w["ret_8b"] - w["mkt_ret_8b"]
    w["mkt_breadth"] = (w["ret_1b"] > 0).groupby(w["ts_utc"]).transform("mean")

    # Next-bar-open entry, exit `horizon` bars later (strictly forward labels, never features).
    entry_open = w.groupby("symbol", sort=False)["open"].shift(-1)
    exit_open = w.groupby("symbol", sort=False)["open"].shift(-(horizon + 1))
    w["entry_open_1h"] = entry_open
    w["fwd_exec_ret"] = exit_open / entry_open - 1.0
    w["exec_value_idr"] = w.groupby("symbol", sort=False)["value_idr"].shift(-1)
    w["sim_ret"] = w["fwd_exec_ret"]

    if label_mode == "triple_barrier":
        tb_lbl, tb_ret = _compute_triple_barrier_1h(
            w, horizon=horizon, pt_mult=pt_mult, sl_mult=sl_mult, drop_neutral=drop_tb_neutral
        )
        w["label_breakout"] = tb_lbl
        w["sim_ret"] = np.where(np.isfinite(tb_ret), tb_ret, w["fwd_exec_ret"])
    elif label_mode == "atr_breakout":
        dyn_thr = (pt_mult * w["atr_14_ratio"].clip(lower=0.005) * math.sqrt(max(1, horizon) / 4.0))
        w["label_breakout"] = np.where(
            w["fwd_exec_ret"].notna() & dyn_thr.notna(),
            (w["fwd_exec_ret"] >= dyn_thr).astype(float),
            np.nan,
        )
    elif label_mode == "direction_net":
        w["label_breakout"] = np.where(
            w["fwd_exec_ret"].notna(),
            (w["fwd_exec_ret"] > round_trip_cost).astype(float),
            np.nan,
        )
    else:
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
