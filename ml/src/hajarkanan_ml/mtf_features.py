"""Generic strictly-causal multi-timeframe feature builder with IHSG/LQ45/IDX30 context."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from hajarkanan_ml.ihsg_features import IHSG_FEATURE_NAMES, merge_ihsg_features

BASE_MTF_FEATURES: list[str] = [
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
    "down_vol_ratio",
    "atr_14_ratio",
    "range_pct",
    "close_loc",
    "body_ratio",
    "gap_open",
    "consec_up_down",
    "rsi_14",
    "rsi_slope_4b",
    "macd_hist_norm",
    "bb_pos",
    "bb_width",
    "bb_squeeze",
    "vwap_dist",
    "ma_dist_8",
    "ma_dist_24",
    "ma_dist_80",
    "ma_8_24_cross",
    "high_24b_dist",
    "low_24b_dist",
    "breakout_24b",
    "vol_ratio_24b",
    "val_ratio_24b",
    "val_z_24b",
    "log_val_idr",
    "obv_slope_8b",
    "cs_ret_1b_rank",
    "cs_ret_8b_rank",
    "cs_val_ratio_rank",
    "cs_vol_rank",
    "cs_rsi_rank",
    "rs_vs_mkt_8b",
    "mkt_ret_8b",
    "mkt_breadth",
    "mkt_breadth_ma5",
    "sector_ret_8b",
    "rs_vs_sector_8b",
]


def _rsi(close: pd.Series, window: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = gain.ewm(alpha=1.0 / window, min_periods=window, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / window, min_periods=window, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    return 100.0 - (100.0 / (1.0 + rs))


def build_mtf_panel(
    bars_df: pd.DataFrame,
    indices_df: pd.DataFrame,
    *,
    key_col: str = "ts_utc",
    sectors_df: pd.DataFrame | None = None,
    use_ihsg: bool = True,
    min_date: str = "",
) -> tuple[pd.DataFrame, list[str]]:
    """Build causal feature panel for 1d, 4h, 1h, 30m, or 15m bars."""
    w = bars_df.copy()
    if "ts_utc" not in w.columns:
        w["ts_utc"] = pd.to_datetime(w["date"]).astype("int64") // 10**9
    if "dt_wib" not in w.columns:
        w["dt_wib"] = w["date"].astype(str)
    if "value_idr" not in w.columns:
        w["value_idr"] = w["close"] * w["volume"]

    w = w[w["close"] > 0].sort_values(["symbol", key_col]).reset_index(drop=True)
    g = w.groupby("symbol", sort=False)

    w["ret_1b"] = g["close"].pct_change(1)
    for n in (2, 4, 8, 16, 40):
        w[f"ret_{n}b"] = g["close"].pct_change(n)

    g = w.groupby("symbol", sort=False)
    w["vol_8b"] = g["ret_1b"].transform(lambda s: s.rolling(8, min_periods=4).std())
    w["vol_24b"] = g["ret_1b"].transform(lambda s: s.rolling(24, min_periods=12).std())
    w["vol_regime"] = w["vol_8b"] / w["vol_24b"].replace(0.0, np.nan)
    w["ret_1b_vol_adj"] = w["ret_1b"] / w["vol_24b"].replace(0.0, np.nan)

    neg_ret = w["ret_1b"].clip(upper=0.0)
    down_sd = neg_ret.groupby(w["symbol"], sort=False).transform(
        lambda s: s.rolling(24, min_periods=12).std()
    )
    w["down_vol_ratio"] = down_sd / w["vol_24b"].replace(0.0, np.nan)

    rng = (w["high"] - w["low"]).replace(0.0, np.nan)
    w["range_pct"] = (w["high"] - w["low"]) / w["close"]
    w["close_loc"] = ((w["close"] - w["low"]) / rng).fillna(0.5)
    w["body_ratio"] = ((w["close"] - w["open"]) / rng).fillna(0.0)
    prev_c = g["close"].shift(1)
    w["prev_close_bar"] = prev_c
    w["gap_open"] = w["open"] / prev_c - 1.0

    # Rolling net up minus down bar count over last 8 bars.
    dir_sgn = np.sign(w["ret_1b"].fillna(0.0))
    w["consec_up_down"] = dir_sgn.groupby(w["symbol"], sort=False).transform(
        lambda s: s.rolling(8, min_periods=4).sum()
    )

    tr = pd.concat(
        [
            (w["high"] - w["low"]).abs(),
            (w["high"] - prev_c).abs(),
            (w["low"] - prev_c).abs(),
        ],
        axis=1,
    ).max(axis=1)
    atr = tr.groupby(w["symbol"], sort=False).transform(
        lambda s: s.ewm(alpha=1.0 / 14.0, min_periods=14, adjust=False).mean()
    )
    w["atr_14_ratio"] = atr / w["close"]
    w["rsi_14"] = g["close"].transform(lambda s: _rsi(s, 14))
    w["rsi_slope_4b"] = w["rsi_14"] - w.groupby("symbol", sort=False)["rsi_14"].shift(4)

    ema12 = g["close"].transform(lambda s: s.ewm(span=12, min_periods=12, adjust=False).mean())
    ema26 = g["close"].transform(lambda s: s.ewm(span=26, min_periods=20, adjust=False).mean())
    macd = ema12 - ema26
    macd_sig = macd.groupby(w["symbol"], sort=False).transform(
        lambda s: s.ewm(span=9, min_periods=6, adjust=False).mean()
    )
    w["macd_hist_norm"] = (macd - macd_sig) / w["close"]

    bb_ma = g["close"].transform(lambda s: s.rolling(20, min_periods=10).mean())
    bb_sd = g["close"].transform(lambda s: s.rolling(20, min_periods=10).std())
    w["bb_width"] = (2.0 * bb_sd) / bb_ma.replace(0.0, np.nan)
    bb_w_ma = w["bb_width"].groupby(w["symbol"], sort=False).transform(
        lambda s: s.rolling(40, min_periods=15).mean()
    )
    w["bb_squeeze"] = w["bb_width"] / bb_w_ma.replace(0.0, np.nan)
    w["bb_pos"] = (w["close"] - (bb_ma - 2.0 * bb_sd)) / (4.0 * bb_sd).replace(0.0, np.nan)

    # Causal rolling VWAP proxy (within-day for intraday, 10-day rolling for daily).
    if key_col == "date":
        pv = (w["close"] * w["volume"]).groupby(w["symbol"], sort=False).transform(
            lambda s: s.rolling(10, min_periods=5).sum()
        )
        cv = w["volume"].groupby(w["symbol"], sort=False).transform(
            lambda s: s.rolling(10, min_periods=5).sum()
        )
    else:
        pv = (w["close"] * w["volume"]).groupby([w["symbol"], w["date"]], sort=False).cumsum()
        cv = w["volume"].groupby([w["symbol"], w["date"]], sort=False).cumsum()
    w["vwap_dist"] = w["close"] / (pv / cv.replace(0.0, np.nan)) - 1.0

    for n in (8, 24, 80):
        mp = max(4, n // 2)
        ma = g["close"].transform(lambda s, win=n, m=mp: s.rolling(win, min_periods=m).mean())
        w[f"ma_dist_{n}"] = w["close"] / ma - 1.0
    w["ma_8_24_cross"] = w["ma_dist_24"] - w["ma_dist_8"]

    hi24 = g["high"].transform(lambda s: s.rolling(24, min_periods=12).max())
    lo24 = g["low"].transform(lambda s: s.rolling(24, min_periods=12).min())
    w["high_24b_dist"] = w["close"] / hi24 - 1.0
    w["low_24b_dist"] = w["close"] / lo24 - 1.0
    w["breakout_24b"] = (w["close"] >= hi24.groupby(w["symbol"], sort=False).shift(1)).astype(float)

    vol_ma = g["volume"].transform(lambda s: s.rolling(24, min_periods=12).mean())
    val_ma = g["value_idr"].transform(lambda s: s.rolling(24, min_periods=12).mean())
    val_sd = g["value_idr"].transform(lambda s: s.rolling(24, min_periods=12).std())
    w["vol_ratio_24b"] = w["volume"] / vol_ma.replace(0.0, np.nan)
    w["val_ratio_24b"] = w["value_idr"] / val_ma.replace(0.0, np.nan)
    w["val_z_24b"] = (w["value_idr"] - val_ma) / val_sd.replace(0.0, np.nan)
    w["log_val_idr"] = np.log1p(w["value_idr"].clip(lower=0.0))

    signed_vol = np.sign(w["close"] - w["open"]) * w["volume"]
    obv_8 = signed_vol.groupby(w["symbol"], sort=False).transform(
        lambda s: s.rolling(8, min_periods=4).sum()
    )
    w["obv_slope_8b"] = obv_8 / (vol_ma * 8.0).replace(0.0, np.nan)

    # Cross-sectional market features (strictly same timestamp, no lookahead).
    w["cs_ret_1b_rank"] = w.groupby(key_col)["ret_1b"].rank(pct=True)
    w["cs_ret_8b_rank"] = w.groupby(key_col)["ret_8b"].rank(pct=True)
    w["cs_val_ratio_rank"] = w.groupby(key_col)["val_ratio_24b"].rank(pct=True)
    w["cs_vol_rank"] = w.groupby(key_col)["vol_24b"].rank(pct=True)
    w["cs_rsi_rank"] = w.groupby(key_col)["rsi_14"].rank(pct=True)
    w["mkt_ret_8b"] = w.groupby(key_col)["ret_8b"].transform("median")
    w["rs_vs_mkt_8b"] = w["ret_8b"] - w["mkt_ret_8b"]
    br = (w["ret_1b"] > 0).groupby(w[key_col]).transform("mean")
    w["mkt_breadth"] = br
    # Rolling breadth trend over unique timestamps (causal).
    br_ser = br.groupby(w[key_col]).first().sort_index()
    br_ma5 = br_ser.rolling(5, min_periods=2).mean()
    w["mkt_breadth_ma5"] = w[key_col].map(br_ma5)

    if sectors_df is not None and not sectors_df.empty and "sector" in sectors_df.columns:
        sec_map = sectors_df[["symbol", "sector"]].drop_duplicates("symbol")
        w = w.merge(sec_map, on="symbol", how="left")
        w["sector"] = w["sector"].fillna("Unknown")
        w["sector_ret_8b"] = w.groupby([key_col, "sector"])["ret_8b"].transform("median")
        w["rs_vs_sector_8b"] = w["ret_8b"] - w["sector_ret_8b"]
        w = w.drop(columns=["sector"])
    else:
        w["sector_ret_8b"] = w["mkt_ret_8b"]
        w["rs_vs_sector_8b"] = w["rs_vs_mkt_8b"]

    feat_cols = list(BASE_MTF_FEATURES)
    if key_col != "date":
        hours = w["dt_wib"].str.slice(11, 13).astype(float)
        w["hour_sin"] = np.sin(2.0 * math.pi * hours / 24.0)
        w["hour_cos"] = np.cos(2.0 * math.pi * hours / 24.0)
        w["is_session2"] = (hours >= 13.0).astype(float)
        feat_cols.extend(["hour_sin", "hour_cos", "is_session2"])

    if use_ihsg and not indices_df.empty:
        w = merge_ihsg_features(
            w,
            indices_df,
            key_col=key_col,
            ret_cols=("ret_1b", "ret_4b", "ret_8b", "ret_16b"),
        )
        feat_cols.extend(IHSG_FEATURE_NAMES)

    if min_date:
        w = w[w["date"] >= min_date].copy()
    w = w.sort_values(["symbol", key_col]).reset_index(drop=True)
    for col in feat_cols:
        vals = pd.to_numeric(w[col], errors="coerce").replace([np.inf, -np.inf], np.nan)
        w[col] = vals.astype(np.float32)
    return w, feat_cols
