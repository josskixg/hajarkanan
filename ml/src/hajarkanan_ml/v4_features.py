"""Strictly causal v4 1H feature panel: OHLCV+sector + shifted 4H/1D MTF + official IDX flow."""

from __future__ import annotations

import numpy as np
import pandas as pd

from hajarkanan_ml.mtf_features import _rsi, build_mtf_panel

RAW_GLOBAL_COLS = {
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
    "mkt_ret_8b",
    "mkt_breadth",
    "mkt_breadth_ma5",
}

H4_FEATURES: list[str] = [
    "h4_ret_2b",
    "h4_ret_4b",
    "h4_ma_dist_12",
    "h4_rsi_14",
    "h4_vol_ratio_12",
]

D1_FEATURES: list[str] = [
    "d1_ret_1",
    "d1_ret_5",
    "d1_ma_dist_10",
    "d1_ma_dist_20",
    "d1_rsi_14",
    "d1_vol_ratio_10",
    "d1_trend_up",
]

IDX_FLOW_FEATURES: list[str] = [
    "idx_fnet_ratio_1d",
    "idx_fbuy_share_1d",
    "idx_fpart_1d",
    "idx_fnet_ratio_5d",
    "idx_fnet_ratio_20d",
    "idx_fnet_z_20d",
    "idx_fnet_streak_5d",
    "idx_freq_ratio_20d",
    "idx_avg_trade_ratio_20d",
    "idx_smart_money_log",
]


def build_h4_shifted(bars_4h: pd.DataFrame) -> pd.DataFrame:
    """Compute 4H stock indicators and shift forward 1 completed bar for zero lookahead."""
    w = bars_4h[["symbol", "ts_utc", "close", "volume"]].copy()
    w["symbol"] = w["symbol"].astype(str)
    w["ts_utc"] = w["ts_utc"].astype(np.int64)
    w = w[w["close"] > 0].sort_values(["symbol", "ts_utc"]).reset_index(drop=True)
    g = w.groupby("symbol", sort=False)
    w["h4_ret_2b"] = g["close"].pct_change(2)
    w["h4_ret_4b"] = g["close"].pct_change(4)
    ma12 = g["close"].transform(lambda s: s.rolling(12, min_periods=6).mean())
    w["h4_ma_dist_12"] = w["close"] / ma12.replace(0.0, np.nan) - 1.0
    w["h4_rsi_14"] = g["close"].transform(lambda s: _rsi(s, 14))
    vma12 = g["volume"].transform(lambda s: s.rolling(12, min_periods=6).mean())
    w["h4_vol_ratio_12"] = w["volume"] / vma12.replace(0.0, np.nan)

    g = w.groupby("symbol", sort=False)
    out = pd.DataFrame({"symbol": w["symbol"], "ts_utc": w["ts_utc"]})
    out["h4_src_ts"] = g["ts_utc"].shift(1)
    for col in H4_FEATURES:
        out[col] = g[col].shift(1).replace([np.inf, -np.inf], np.nan).astype(np.float32)
    return out


def build_d1_and_idx_shifted(bars_daily: pd.DataFrame) -> pd.DataFrame:
    """Compute daily stock trend + official IDX foreign/frequency flow, shifted by 1 trading day."""
    need = ["symbol", "date", "close", "volume", "value_idr"]
    opt = ["foreign_buy", "foreign_sell", "foreign_net", "frequency"]
    cols = need + [c for c in opt if c in bars_daily.columns]
    w = bars_daily[cols].copy()
    w["symbol"] = w["symbol"].astype(str)
    w["date"] = w["date"].astype(str)
    w = w[w["close"] > 0].sort_values(["symbol", "date"]).drop_duplicates(["symbol", "date"], keep="last").reset_index(drop=True)

    g = w.groupby("symbol", sort=False)
    w["d1_ret_1"] = g["close"].pct_change(1)
    w["d1_ret_5"] = g["close"].pct_change(5)
    ma10 = g["close"].transform(lambda s: s.rolling(10, min_periods=5).mean())
    ma20 = g["close"].transform(lambda s: s.rolling(20, min_periods=10).mean())
    w["d1_ma_dist_10"] = w["close"] / ma10.replace(0.0, np.nan) - 1.0
    w["d1_ma_dist_20"] = w["close"] / ma20.replace(0.0, np.nan) - 1.0
    w["d1_rsi_14"] = g["close"].transform(lambda s: _rsi(s, 14))
    vma10 = g["volume"].transform(lambda s: s.rolling(10, min_periods=5).mean())
    w["d1_vol_ratio_10"] = w["volume"] / vma10.replace(0.0, np.nan)
    w["d1_trend_up"] = np.where(ma20.notna(), (w["close"] > ma20).astype(np.float32), np.nan)

    has_idx = all(c in w.columns for c in opt)
    if has_idx:
        vol = w["volume"].replace(0.0, np.nan).astype(np.float64)
        freq = w["frequency"].replace(0.0, np.nan).astype(np.float64)
        val = w["value_idr"].replace(0.0, np.nan).astype(np.float64)
        fnet = w["foreign_net"].astype(np.float64)
        fbuy = w["foreign_buy"].astype(np.float64)
        fsell = w["foreign_sell"].astype(np.float64)
        fnet_r = (fnet / vol).clip(-1.0, 1.0)
        fpos = (fnet > 0).astype(np.float64)
        avg_tr = val / freq
        tmp = pd.DataFrame({"symbol": w["symbol"], "fnet": fnet, "vol": vol, "fnet_r": fnet_r, "fpos": fpos, "freq": freq, "avg_tr": avg_tr})
        gt = tmp.groupby("symbol", sort=False)
        w["idx_fnet_ratio_1d"] = fnet_r
        w["idx_fbuy_share_1d"] = (fbuy / vol).clip(0.0, 1.0)
        w["idx_fpart_1d"] = ((fbuy + fsell) / (2.0 * vol)).clip(0.0, 1.0)
        w["idx_fnet_ratio_5d"] = (gt["fnet"].transform(lambda s: s.rolling(5, min_periods=2).sum()) / gt["vol"].transform(lambda s: s.rolling(5, min_periods=2).sum())).clip(-1.0, 1.0)
        w["idx_fnet_ratio_20d"] = (gt["fnet"].transform(lambda s: s.rolling(20, min_periods=5).sum()) / gt["vol"].transform(lambda s: s.rolling(20, min_periods=5).sum())).clip(-1.0, 1.0)
        f_mu = gt["fnet_r"].transform(lambda s: s.rolling(20, min_periods=5).mean())
        f_sd = gt["fnet_r"].transform(lambda s: s.rolling(20, min_periods=5).std()).replace(0.0, np.nan)
        w["idx_fnet_z_20d"] = ((fnet_r - f_mu) / f_sd).clip(-6.0, 6.0)
        w["idx_fnet_streak_5d"] = gt["fpos"].transform(lambda s: s.rolling(5, min_periods=2).mean())
        fr_ma = gt["freq"].transform(lambda s: s.rolling(20, min_periods=5).mean()).replace(0.0, np.nan)
        at_ma = gt["avg_tr"].transform(lambda s: s.rolling(20, min_periods=5).mean()).replace(0.0, np.nan)
        w["idx_freq_ratio_20d"] = (freq / fr_ma).clip(0.0, 20.0)
        w["idx_avg_trade_ratio_20d"] = (avg_tr / at_ma).clip(0.0, 20.0)
        w["idx_smart_money_log"] = np.log1p(avg_tr.clip(lower=0.0))
    else:
        for col in IDX_FLOW_FEATURES:
            w[col] = np.nan

    g = w.groupby("symbol", sort=False)
    out = pd.DataFrame({"symbol": w["symbol"], "date": w["date"]})
    out["d1_src_date"] = g["date"].shift(1)
    out["d1_prev_close"] = g["close"].shift(1).astype(np.float32)
    for col in D1_FEATURES + IDX_FLOW_FEATURES:
        out[col] = g[col].shift(1).replace([np.inf, -np.inf], np.nan).astype(np.float32)
    return out


def build_ihsg_gate_table(indices_1d: pd.DataFrame) -> pd.DataFrame:
    """External prev-day IHSG regime table (NEVER passed into tree splits)."""
    if indices_1d.empty:
        return pd.DataFrame(columns=["date", "ihsg_src_date", "ihsg_up_prev"])
    ih = indices_1d[indices_1d["symbol"].astype(str) == "IHSG"][["date", "close"]].copy()
    ih["date"] = ih["date"].astype(str)
    ih = ih.sort_values("date").drop_duplicates("date", keep="last").reset_index(drop=True)
    ma20 = ih["close"].rolling(20, min_periods=10).mean()
    ma60 = ih["close"].rolling(60, min_periods=20).mean()
    up_raw = np.where(ma60.notna(), ((ih["close"] > ma20) & (ma20 >= ma60)).astype(np.float32), np.nan)
    ih["ihsg_up_prev"] = pd.Series(up_raw).shift(1).astype(np.float32)
    ih["ihsg_src_date"] = ih["date"].shift(1)
    return ih[["date", "ihsg_src_date", "ihsg_up_prev"]]


def _bei_ara_pct(prev_close: pd.Series) -> pd.Series:
    return pd.Series(
        np.where(prev_close <= 200.0, 0.35, np.where(prev_close <= 5000.0, 0.25, 0.20)),
        index=prev_close.index,
        dtype=np.float32,
    )


def build_v4_1h_panel(
    bars_1h: pd.DataFrame,
    bars_4h: pd.DataFrame,
    bars_daily: pd.DataFrame,
    indices_1d: pd.DataFrame,
    sectors_df: pd.DataFrame | None = None,
    *,
    min_date: str = "2023-01-01",
) -> tuple[pd.DataFrame, list[str]]:
    """Build strictly causal 69-feature 1H panel with 4H/1D MTF and official IDX flow."""
    panel, fc_raw = build_mtf_panel(
        bars_1h,
        pd.DataFrame(),
        key_col="ts_utc",
        sectors_df=sectors_df,
        use_ihsg=False,
        min_date=min_date,
    )
    base_cols = [c for c in fc_raw if c not in RAW_GLOBAL_COLS and not c.startswith(("ihsg_", "lq45_", "idx30_"))]
    panel["symbol"] = panel["symbol"].astype(str)
    panel["date"] = panel["date"].astype(str)
    panel["ts_utc"] = panel["ts_utc"].astype(np.int64)

    h4 = build_h4_shifted(bars_4h)
    liq_syms = set(panel["symbol"].unique())
    bd_sub = bars_daily[bars_daily["symbol"].astype(str).isin(liq_syms)].copy()
    d1 = build_d1_and_idx_shifted(bd_sub)
    ih = build_ihsg_gate_table(indices_1d)

    merged = pd.merge_asof(
        panel.sort_values("ts_utc").reset_index(drop=True),
        h4.sort_values("ts_utc").reset_index(drop=True),
        on="ts_utc",
        by="symbol",
        direction="backward",
    )
    merged = merged.merge(d1, on=["symbol", "date"], how="left")
    merged = merged.merge(ih, on="date", how="left")
    merged = merged.sort_values(["symbol", "ts_utc"]).reset_index(drop=True)

    # Strict causality assertions.
    h4_ok = merged["h4_src_ts"].notna()
    d1_ok = merged["d1_src_date"].notna()
    ih_ok = merged["ihsg_src_date"].notna()
    if h4_ok.any() and not bool((merged.loc[h4_ok, "h4_src_ts"] < merged.loc[h4_ok, "ts_utc"]).all()):
        raise ValueError("Causal violation: 4H source timestamp is not strictly before 1H bar")
    if d1_ok.any() and not bool((merged.loc[d1_ok, "d1_src_date"] < merged.loc[d1_ok, "date"]).all()):
        raise ValueError("Causal violation: 1D/IDX source date is not strictly before 1H bar date")
    if ih_ok.any() and not bool((merged.loc[ih_ok, "ihsg_src_date"] < merged.loc[ih_ok, "date"]).all()):
        raise ValueError("Causal violation: IHSG gate date is not strictly before 1H bar date")

    ara_lim = _bei_ara_pct(merged["d1_prev_close"].fillna(merged["close"].astype(np.float32)))
    near_ara = merged["d1_prev_close"].notna() & (merged["close"] >= merged["d1_prev_close"] * (1.0 + ara_lim - 0.005))
    ret_1b = merged["ret_1b"].fillna(0.0)
    merged["ara_lock"] = ((ret_1b >= 0.24) | ((merged["high"] == merged["low"]) & (ret_1b >= 0.19)) | near_ara).astype(bool)

    feat_cols = base_cols + H4_FEATURES + D1_FEATURES + IDX_FLOW_FEATURES
    return merged, feat_cols
