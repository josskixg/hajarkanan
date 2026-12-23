"""Strictly causal daily feature panels for regular-board IDX BSJP and BPJS (FCA-filtered)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from hajarkanan_ml.v4_features import (
    D1_FEATURES,
    IDX_FLOW_FEATURES,
    _bei_ara_pct,
    build_d1_and_idx_shifted,
    build_ihsg_gate_table,
)

BSJP_INTRADAY_COLS: list[str] = [
    "day_ret_to_15",
    "day_range_pct",
    "day_close_loc",
    "s2_ret_14_15",
    "s1_to_s2_ret",
    "s2_vol_share",
    "vwap_dist_15",
    "day_val_idr_log",
    "open_gap_pct",
    "morning_pullback_hi",
    "day_up_bars_ratio",
    "last_bar_body",
    "last_bar_close_loc",
    "last_bar_vol_ratio",
    "day_vol_ratio_20d",
    "cs_day_ret_rank",
    "cs_vol_ratio_rank",
    "cs_close_loc_rank",
    "cs_s2_ret_rank",
    "rs_vs_sector_day",
]

BPJS_INTRADAY_COLS: list[str] = [
    "open_gap_pct",
    "h09_ret",
    "h09_from_prev_c",
    "h09_range_pct",
    "h09_close_loc",
    "h09_body_ratio",
    "h09_vol_ratio_20d",
    "h09_val_idr_log",
    "h09_val_z_20d",
    "h09_hi_vs_prev_hi",
    "h09_lo_vs_prev_lo",
    "cs_gap_rank",
    "cs_h09_ret_rank",
    "cs_h09_vol_rank",
    "cs_h09_cloc_rank",
    "rs_vs_sector_h09",
]

SHARED_D1_COLS: list[str] = D1_FEATURES + IDX_FLOW_FEATURES


def compute_causal_fca_flag(bars_daily: pd.DataFrame) -> pd.DataFrame:
    """Detect BEI FCA (+/-10% periodic call auction) stocks using ONLY T-1 and earlier bars."""
    w = bars_daily[["symbol", "date", "high", "low", "close", "volume"]].copy()
    w["symbol"] = w["symbol"].astype(str)
    w["date"] = w["date"].astype(str)
    w = w[w["close"] > 0].sort_values(["symbol", "date"]).drop_duplicates(["symbol", "date"], keep="last").reset_index(drop=True)
    g = w.groupby("symbol", sort=False)
    ret = g["close"].pct_change(1)
    hit_10 = (ret.abs().between(0.090, 0.106) & ((w["high"] == w["close"]) | (w["low"] == w["close"]))).astype(np.float32)
    big_106 = (ret.abs() > 0.106).astype(np.float32)
    flat_bar = ((w["high"] == w["low"]) & (w["volume"] > 0)).astype(np.float32)
    w["_hit10"] = hit_10
    w["_big106"] = big_106
    w["_flat"] = flat_bar
    g = w.groupby("symbol", sort=False)
    lim15 = g["_hit10"].transform(lambda s: s.shift(1).rolling(15, min_periods=1).sum())
    big15 = g["_big106"].transform(lambda s: s.shift(1).rolling(15, min_periods=1).sum())
    flt5 = g["_flat"].transform(lambda s: s.shift(1).rolling(5, min_periods=1).sum())
    w["is_fca_causal"] = (((lim15 >= 2) & (big15 == 0)) | ((lim15 >= 1) & (flt5 >= 1) & (big15 == 0)) | (flt5 >= 3)).astype(bool)
    return w[["symbol", "date", "is_fca_causal"]]


def _prep_1h(bars_1h: pd.DataFrame, min_date: str) -> pd.DataFrame:
    w = bars_1h[["symbol", "ts_utc", "dt_wib", "date", "open", "high", "low", "close", "volume", "value_idr"]].copy()
    w["symbol"] = w["symbol"].astype(str)
    w["date"] = w["date"].astype(str)
    w["hm"] = w["dt_wib"].astype(str).str.slice(11, 16)
    w = w[(w["date"] >= min_date) & (w["close"] > 0) & (w["open"] > 0)].sort_values(["symbol", "ts_utc"]).reset_index(drop=True)
    return w


def _attach_sector_rs(df: pd.DataFrame, sectors_df: pd.DataFrame | None, ret_col: str, out_col: str) -> pd.DataFrame:
    if sectors_df is not None and not sectors_df.empty and "sector" in sectors_df.columns:
        sec_map = sectors_df[["symbol", "sector"]].copy()
        sec_map["symbol"] = sec_map["symbol"].astype(str)
        sec_map = sec_map.drop_duplicates("symbol")
        out = df.merge(sec_map, on="symbol", how="left")
        out["sector"] = out["sector"].fillna("Unknown")
        med = out.groupby(["date", "sector"])[ret_col].transform("median")
        out[out_col] = out[ret_col] - med
        return out.drop(columns=["sector"])
    out = df.copy()
    med = out.groupby("date")[ret_col].transform("median")
    out[out_col] = out[ret_col] - med
    return out


def _attach_prev_d1_and_ihsg(df: pd.DataFrame, bars_daily: pd.DataFrame, indices_1d: pd.DataFrame) -> pd.DataFrame:
    syms = set(df["symbol"].unique())
    bd_sub = bars_daily[bars_daily["symbol"].astype(str).isin(syms)].copy()
    d1_raw = build_d1_and_idx_shifted(bd_sub)
    fca_raw = compute_causal_fca_flag(bd_sub)

    hl = bd_sub[["symbol", "date", "open", "high", "low", "close"]].copy()
    hl["symbol"] = hl["symbol"].astype(str)
    hl["date"] = hl["date"].astype(str)
    hl = hl.sort_values(["symbol", "date"]).drop_duplicates(["symbol", "date"], keep="last").reset_index(drop=True)
    ghl = hl.groupby("symbol", sort=False)
    hl["d1_prev_high"] = ghl["high"].shift(1).astype(np.float32)
    hl["d1_prev_low"] = ghl["low"].shift(1).astype(np.float32)
    # Official IDX targets (strict exact-date join only, NEVER forward-filled or in feat_cols).
    hl["idx_close_t"] = hl["close"].astype(np.float32)
    hl["idx_nxt_open"] = ghl["open"].shift(-1).astype(np.float32)
    hl["idx_nxt_close"] = ghl["close"].shift(-1).astype(np.float32)
    hl["idx_nxt_date"] = ghl["date"].shift(-1)

    # Also build unshifted last-completed daily state strictly for lagging live dates (date > max daily date).
    # We compute causal features keyed by available_from_date = date (strictly < live_date via next-day shift!).
    feat_src = d1_raw.merge(hl[["symbol", "date", "d1_prev_high", "d1_prev_low"]], on=["symbol", "date"], how="left").merge(fca_raw, on=["symbol", "date"], how="left")
    feat_src["_dt"] = pd.to_datetime(feat_src["date"])
    left_exact = df.merge(
        hl[["symbol", "date", "idx_close_t", "idx_nxt_open", "idx_nxt_close", "idx_nxt_date"]],
        on=["symbol", "date"],
        how="left",
    )
    left_exact["_dt"] = pd.to_datetime(left_exact["date"])
    out = pd.merge_asof(
        left_exact.sort_values("_dt").reset_index(drop=True),
        feat_src.drop(columns=["date"]).sort_values("_dt").reset_index(drop=True),
        on="_dt",
        by="symbol",
        direction="backward",
    )

    # For live dates strictly after bars_daily's max date, refresh is_fca_causal from the last actual daily bar
    # (so e.g. 2026-12-21 still sees IDEA's 2026-12-18 FCA status instead of defaulting to False!).
    bd_max_date = str(hl["date"].max()) if not hl.empty else ""
    if bd_max_date:
        last_bd = bd_sub.copy()
        last_bd["symbol"] = last_bd["symbol"].astype(str)
        last_bd["date"] = last_bd["date"].astype(str)
        last_bd = last_bd.sort_values(["symbol", "date"]).drop_duplicates(["symbol", "date"], keep="last")
        # Include the final completed bar date itself (T_last) for FCA evaluation on dates > bd_max_date.
        g_l = last_bd.groupby("symbol", sort=False)
        ret_l = g_l["close"].pct_change(1)
        last_bd["_h10"] = (ret_l.abs().between(0.090, 0.106) & ((last_bd["high"] == last_bd["close"]) | (last_bd["low"] == last_bd["close"]))).astype(np.float32)
        last_bd["_b106"] = (ret_l.abs() > 0.106).astype(np.float32)
        last_bd["_flt"] = ((last_bd["high"] == last_bd["low"]) & (last_bd["volume"] > 0)).astype(np.float32)
        g_l = last_bd.groupby("symbol", sort=False)
        l15 = g_l["_h10"].transform(lambda s: s.rolling(15, min_periods=1).sum())
        b15 = g_l["_b106"].transform(lambda s: s.rolling(15, min_periods=1).sum())
        f5 = g_l["_flt"].transform(lambda s: s.rolling(5, min_periods=1).sum())
        last_bd["_fca_incl"] = (((l15 >= 2) & (b15 == 0)) | ((l15 >= 1) & (f5 >= 1) & (b15 == 0)) | (f5 >= 3)).astype(bool)
        tail_fca = last_bd.groupby("symbol", sort=False)["_fca_incl"].last().to_dict()
        tail_close = last_bd.groupby("symbol", sort=False)["close"].last().to_dict()
        lag_m = out["date"] > bd_max_date
        if lag_m.any():
            out.loc[lag_m, "is_fca_causal"] = out.loc[lag_m, "symbol"].map(tail_fca).fillna(out.loc[lag_m, "is_fca_causal"])
            out.loc[lag_m, "d1_prev_close"] = out.loc[lag_m, "symbol"].map(tail_close).astype(np.float32)
            out.loc[lag_m, "d1_src_date"] = bd_max_date

    ih = build_ihsg_gate_table(indices_1d)
    if not ih.empty:
        ih["_dt"] = pd.to_datetime(ih["date"])
        out = pd.merge_asof(
            out.sort_values("_dt").reset_index(drop=True),
            ih.drop(columns=["date"]).sort_values("_dt").reset_index(drop=True),
            on="_dt",
            direction="backward",
        )
    else:
        out["ihsg_src_date"] = np.nan
        out["ihsg_up_prev"] = np.nan

    out = out.drop(columns=["_dt"]).sort_values(["symbol", "date"]).reset_index(drop=True)
    out["is_fca_causal"] = out["is_fca_causal"].fillna(False).astype(bool)
    d1_ok = out["d1_src_date"].notna()
    if d1_ok.any() and not bool((out.loc[d1_ok, "d1_src_date"] < out.loc[d1_ok, "date"]).all()):
        raise ValueError("Causal violation: D1/IDX source date is not strictly before signal date")
    return out


def build_bsjp_panel(
    bars_1h: pd.DataFrame,
    bars_daily: pd.DataFrame,
    indices_1d: pd.DataFrame,
    sectors_df: pd.DataFrame | None = None,
    *,
    min_date: str = "2023-01-01",
) -> tuple[pd.DataFrame, list[str]]:
    """Build daily BSJP panel decided at end of 15:00 bar with OFFICIAL IDX overnight targets."""
    w = _prep_1h(bars_1h, min_date)
    b16 = w[w["hm"] == "16:00"].groupby(["symbol", "date"], as_index=False).agg(entry_16o=("open", "first"))
    b09 = w[w["hm"] == "09:00"].groupby(["symbol", "date"], as_index=False).agg(d_09o=("open", "first"), d_09h=("high", "max"), d_09l=("low", "min"))
    b10 = w[w["hm"] == "10:00"].groupby(["symbol", "date"], as_index=False).agg(d_10o=("open", "first"), d_10h=("high", "max"), d_10l=("low", "min"))

    # Features use strictly bars 09:00..15:00 ONLY (<= 15:00 bar).
    f15 = w[w["hm"] <= "15:00"].copy()
    f15["is_s2"] = (f15["hm"] >= "13:00").astype(np.float64)
    f15["is_up"] = (f15["close"] > f15["open"]).astype(np.float64)
    f15["s2_vol"] = f15["volume"] * f15["is_s2"]
    f15["pv"] = f15["close"] * f15["volume"]

    day = f15.groupby(["symbol", "date"], sort=True, as_index=False).agg(
        open_09=("open", "first"),
        hi_15=("high", "max"),
        lo_15=("low", "min"),
        close_15=("close", "last"),
        vol_15=("volume", "sum"),
        val_15=("value_idr", "sum"),
        s2_vol=("s2_vol", "sum"),
        pv_15=("pv", "sum"),
        day_up_bars_ratio=("is_up", "mean"),
        last_open=("open", "last"),
        last_high=("high", "last"),
        last_low=("low", "last"),
        last_vol=("volume", "last"),
    )
    b11 = f15[f15["hm"] <= "11:00"].groupby(["symbol", "date"], as_index=False).agg(c_11=("close", "last"))
    b14 = f15[f15["hm"] == "14:00"].groupby(["symbol", "date"], as_index=False).agg(c_14=("close", "last"))
    day = (
        day.merge(b11, on=["symbol", "date"], how="left")
        .merge(b14, on=["symbol", "date"], how="left")
        .merge(b16, on=["symbol", "date"], how="left")
        .merge(b09, on=["symbol", "date"], how="left")
        .merge(b10, on=["symbol", "date"], how="left")
        .sort_values(["symbol", "date"])
        .reset_index(drop=True)
    )
    day = _attach_prev_d1_and_ihsg(day, bars_daily, indices_1d)

    g = day.groupby("symbol", sort=False)
    vma20 = g["vol_15"].transform(lambda s: s.shift(1).rolling(20, min_periods=5).mean()).replace(0.0, np.nan)
    lva20 = g["last_vol"].transform(lambda s: s.shift(1).rolling(20, min_periods=5).mean()).replace(0.0, np.nan)
    vwap = day["pv_15"] / day["vol_15"].replace(0.0, np.nan)
    rng = (day["hi_15"] - day["lo_15"]).replace(0.0, np.nan)
    lrng = (day["last_high"] - day["last_low"]).replace(0.0, np.nan)

    day["day_ret_to_15"] = day["close_15"] / day["open_09"] - 1.0
    day["day_range_pct"] = (day["hi_15"] - day["lo_15"]) / day["close_15"]
    day["day_close_loc"] = ((day["close_15"] - day["lo_15"]) / rng).fillna(0.5)
    day["s2_ret_14_15"] = day["close_15"] / day["c_14"].replace(0.0, np.nan) - 1.0
    day["s1_to_s2_ret"] = day["close_15"] / day["c_11"].replace(0.0, np.nan) - 1.0
    day["s2_vol_share"] = (day["s2_vol"] / day["vol_15"].replace(0.0, np.nan)).fillna(0.0)
    day["vwap_dist_15"] = day["close_15"] / vwap.replace(0.0, np.nan) - 1.0
    day["day_val_idr_log"] = np.log1p(day["val_15"].clip(lower=0.0))
    day["open_gap_pct"] = day["open_09"] / day["d1_prev_close"].replace(0.0, np.nan) - 1.0
    day["morning_pullback_hi"] = day["close_15"] / day["hi_15"].replace(0.0, np.nan) - 1.0
    day["last_bar_body"] = ((day["close_15"] - day["last_open"]) / lrng).fillna(0.0)
    day["last_bar_close_loc"] = ((day["close_15"] - day["last_low"]) / lrng).fillna(0.5)
    day["last_bar_vol_ratio"] = (day["last_vol"] / lva20).clip(0.0, 20.0)
    day["day_vol_ratio_20d"] = (day["vol_15"] / vma20).clip(0.0, 20.0)

    day["cs_day_ret_rank"] = day.groupby("date")["day_ret_to_15"].rank(pct=True)
    day["cs_vol_ratio_rank"] = day.groupby("date")["day_vol_ratio_20d"].rank(pct=True)
    day["cs_close_loc_rank"] = day.groupby("date")["day_close_loc"].rank(pct=True)
    day["cs_s2_ret_rank"] = day.groupby("date")["s2_ret_14_15"].rank(pct=True)
    day = _attach_sector_rs(day, sectors_df, "day_ret_to_15", "rs_vs_sector_day")

    g = day.groupby("symbol", sort=False)
    day["nxt_09o"] = g["d_09o"].shift(-1)
    day["nxt_10o"] = g["d_10o"].shift(-1)
    day["nxt_date"] = g["date"].shift(-1)
    # Official IDX overnight targets (eliminates TradingView 16:00/09:00 sign artifacts like PACK).
    day["bsjp_idx_ret_09"] = day["idx_nxt_open"] / day["idx_close_t"].replace(0.0, np.nan) - 1.0
    day["bsjp_idx_ret_c2c"] = day["idx_nxt_close"] / day["idx_close_t"].replace(0.0, np.nan) - 1.0
    entry_px = day["entry_16o"].fillna(day["close_15"])
    day["bsjp_entry_px"] = day["idx_close_t"].fillna(entry_px)
    day["bsjp_ret_09"] = day["nxt_09o"] / entry_px.replace(0.0, np.nan) - 1.0
    day["bsjp_ret_10"] = day["nxt_10o"] / entry_px.replace(0.0, np.nan) - 1.0

    ara_lim = _bei_ara_pct(day["d1_prev_close"].fillna(day["close_15"].astype(np.float32)))
    day_ret_prev = day["close_15"] / day["d1_prev_close"].replace(0.0, np.nan) - 1.0
    near_ara = day["d1_prev_close"].notna() & (day["close_15"] >= day["d1_prev_close"] * (1.0 + ara_lim - 0.005))
    # Block both regular ARA and locked ~+10% FCA day-1 spikes at 15:59.
    locked_10 = (day_ret_prev >= 0.092) & (day["close_15"] >= day["hi_15"] * 0.999)
    day["ara_lock"] = (near_ara | (day_ret_prev >= 0.24) | locked_10).astype(bool)
    day["exec_ok"] = (~day["ara_lock"]) & (~day["is_fca_causal"]) & (day["close_15"] >= 100.0) & (day["val_15"] >= 5e8)

    feat_cols = BSJP_INTRADAY_COLS + SHARED_D1_COLS
    for c in feat_cols:
        day[c] = pd.to_numeric(day[c], errors="coerce").replace([np.inf, -np.inf], np.nan).astype(np.float32)
    return day, feat_cols


def build_bpjs_panel(
    bars_1h: pd.DataFrame,
    bars_daily: pd.DataFrame,
    indices_1d: pd.DataFrame,
    sectors_df: pd.DataFrame | None = None,
    *,
    min_date: str = "2023-01-01",
) -> tuple[pd.DataFrame, list[str]]:
    """Build daily BPJS panel decided at end of 09:00 bar (regular-board, FCA-filtered)."""
    w = _prep_1h(bars_1h, min_date)
    b09 = w[w["hm"] == "09:00"].groupby(["symbol", "date"], sort=True, as_index=False).agg(
        o09=("open", "first"),
        h09=("high", "max"),
        l09=("low", "min"),
        c09=("close", "last"),
        v09=("volume", "sum"),
        val09=("value_idr", "sum"),
    )
    b10 = w[w["hm"] == "10:00"].groupby(["symbol", "date"], as_index=False).agg(o10=("open", "first"))
    b15 = w[w["hm"] == "15:00"].groupby(["symbol", "date"], as_index=False).agg(c15=("close", "last"))
    b16 = w[w["hm"] == "16:00"].groupby(["symbol", "date"], as_index=False).agg(o16=("open", "first"), c16=("close", "last"))

    day = (
        b09.merge(b10, on=["symbol", "date"], how="left")
        .merge(b15, on=["symbol", "date"], how="left")
        .merge(b16, on=["symbol", "date"], how="left")
        .sort_values(["symbol", "date"])
        .reset_index(drop=True)
    )
    day = _attach_prev_d1_and_ihsg(day, bars_daily, indices_1d)

    g = day.groupby("symbol", sort=False)
    vma20 = g["v09"].transform(lambda s: s.shift(1).rolling(20, min_periods=5).mean()).replace(0.0, np.nan)
    vl_mu = g["val09"].transform(lambda s: s.shift(1).rolling(20, min_periods=5).mean())
    vl_sd = g["val09"].transform(lambda s: s.shift(1).rolling(20, min_periods=5).std()).replace(0.0, np.nan)
    rng = (day["h09"] - day["l09"]).replace(0.0, np.nan)

    day["open_gap_pct"] = day["o09"] / day["d1_prev_close"].replace(0.0, np.nan) - 1.0
    day["h09_ret"] = day["c09"] / day["o09"] - 1.0
    day["h09_from_prev_c"] = day["c09"] / day["d1_prev_close"].replace(0.0, np.nan) - 1.0
    day["h09_range_pct"] = (day["h09"] - day["l09"]) / day["c09"]
    day["h09_close_loc"] = ((day["c09"] - day["l09"]) / rng).fillna(0.5)
    day["h09_body_ratio"] = ((day["c09"] - day["o09"]) / rng).fillna(0.0)
    day["h09_vol_ratio_20d"] = (day["v09"] / vma20).clip(0.0, 20.0)
    day["h09_val_idr_log"] = np.log1p(day["val09"].clip(lower=0.0))
    day["h09_val_z_20d"] = ((day["val09"] - vl_mu) / vl_sd).clip(-6.0, 10.0)
    day["h09_hi_vs_prev_hi"] = day["h09"] / day["d1_prev_high"].replace(0.0, np.nan) - 1.0
    day["h09_lo_vs_prev_lo"] = day["l09"] / day["d1_prev_low"].replace(0.0, np.nan) - 1.0

    day["cs_gap_rank"] = day.groupby("date")["open_gap_pct"].rank(pct=True)
    day["cs_h09_ret_rank"] = day.groupby("date")["h09_ret"].rank(pct=True)
    day["cs_h09_vol_rank"] = day.groupby("date")["h09_vol_ratio_20d"].rank(pct=True)
    day["cs_h09_cloc_rank"] = day.groupby("date")["h09_close_loc"].rank(pct=True)
    day = _attach_sector_rs(day, sectors_df, "h09_from_prev_c", "rs_vs_sector_h09")

    entry_px = day["o10"]
    exit_px = day["o16"].fillna(day["c15"])
    day["bpjs_entry_px"] = entry_px
    day["bpjs_exit_px"] = exit_px
    day["bpjs_ret_16"] = exit_px / entry_px.replace(0.0, np.nan) - 1.0

    ara_lim = _bei_ara_pct(day["d1_prev_close"].fillna(day["c09"].astype(np.float32)))
    near_ara = day["d1_prev_close"].notna() & (day["c09"] >= day["d1_prev_close"] * (1.0 + ara_lim - 0.005))
    locked_10 = (day["h09_from_prev_c"].fillna(0.0) >= 0.092) & (day["c09"] >= day["h09"] * 0.999)
    day["ara_lock"] = (near_ara | (day["h09_from_prev_c"].fillna(0.0) >= 0.24) | locked_10).astype(bool)
    day["exec_ok"] = (~day["ara_lock"]) & (~day["is_fca_causal"]) & (day["c09"] >= 100.0) & (day["val09"] >= 2e8)

    feat_cols = BPJS_INTRADAY_COLS + SHARED_D1_COLS
    for c in feat_cols:
        day[c] = pd.to_numeric(day[c], errors="coerce").replace([np.inf, -np.inf], np.nan).astype(np.float32)
    return day, feat_cols
