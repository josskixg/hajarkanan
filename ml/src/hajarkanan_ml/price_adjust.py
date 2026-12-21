"""Split-adjustment using the TradingView daily reference plus intraday repair.

TradingView daily bars are split-adjusted (``adjustment: splits``) and do not
apply dividends.  We use their split factor against official IDX raw closes to
build a single consistent adjusted series, repairing isolated one-day factor
glitches that TradingView occasionally emits around corporate actions.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

TV_DAILY_COLS = ["symbol", "date", "open", "high", "low", "close", "volume"]
_PRICE_COLS = ("open", "high", "low", "close")


def normalize_tv_daily(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize TradingView daily reference rows to canonical symbol/date keys."""
    if df.empty:
        return pd.DataFrame(columns=TV_DAILY_COLS)
    out = df.copy()
    out["symbol"] = (
        out["symbol"].astype(str).str.strip().str.upper().str.removesuffix(".JK")
    )
    out["date"] = pd.to_datetime(out["date"]).dt.strftime("%Y-%m-%d")
    for col in ("open", "high", "low", "close", "volume"):
        if col not in out.columns:
            out[col] = np.nan
        out[col] = pd.to_numeric(out[col], errors="coerce")
    out = out.dropna(subset=["symbol", "date", "close"])
    out = out[out["close"] > 0]
    out = out.drop_duplicates(subset=["symbol", "date"], keep="last")
    return out.sort_values(["symbol", "date"]).reset_index(drop=True)


def load_tv_daily_reference(directory: Path) -> pd.DataFrame:
    """Load all parquet files from the raw TradingView daily reference dir."""
    if not directory.exists():
        return pd.DataFrame(columns=TV_DAILY_COLS)
    files = sorted(directory.glob("*.parquet"))
    if not files:
        return pd.DataFrame(columns=TV_DAILY_COLS)
    frames = [pd.read_parquet(f) for f in files]
    return normalize_tv_daily(pd.concat(frames, ignore_index=True))


def _clean_factor(s: pd.Series) -> pd.Series:
    """Replace isolated one-day factor outliers using the stable neighbors."""
    matched = s.dropna()
    out = s.copy()
    if len(matched) >= 3:
        prev = matched.shift(1)
        nxt = matched.shift(-1)
        with np.errstate(invalid="ignore", divide="ignore"):
            isolated = (
                prev.notna()
                & nxt.notna()
                & ((prev / nxt - 1.0).abs() < 0.002)
                & ((matched / prev - 1.0).abs() > 0.01)
            )
        out.loc[matched.index[isolated.fillna(False)]] = np.nan
    return out.ffill().bfill()


def apply_tv_daily_adjustment(
    daily: pd.DataFrame, tv_daily: pd.DataFrame
) -> pd.DataFrame:
    """Set split-adjusted ``adj_close`` from TV daily factor when reference exists.

    Symbols without a TradingView reference keep their existing ``adj_close``
    (Yahoo fallback or close).  Zero-volume rows inherit the symbol's factor.
    """
    if daily.empty or tv_daily.empty:
        return daily
    tv = normalize_tv_daily(tv_daily)
    if tv.empty:
        return daily
    work = daily.copy().sort_values(["symbol", "date"]).reset_index(drop=True)
    work = work.merge(
        tv[["symbol", "date", "close"]].rename(columns={"close": "_tv_close"}),
        on=["symbol", "date"],
        how="left",
    )
    valid = work["_tv_close"].notna() & (work["close"] > 0)
    work["_tv_factor"] = np.where(valid, work["_tv_close"] / work["close"], np.nan)
    work["_factor"] = work.groupby("symbol", sort=False, group_keys=False)[
        "_tv_factor"
    ].transform(_clean_factor)
    has_ref = work["_factor"].notna()
    work["adj_close"] = np.where(
        has_ref, work["close"] * work["_factor"], work["adj_close"]
    )
    return work.drop(columns=["_tv_close", "_tv_factor", "_factor"])


def build_daily_reference(daily: pd.DataFrame, tv_daily: pd.DataFrame) -> pd.DataFrame:
    """Build cleaned split-adjusted daily OHLCV for intraday validation.

    Official IDX OHLCV scaled by the cleaned factor is preferred where curated
    daily bars exist; TV daily fills dates outside the curated history.
    """
    tv = normalize_tv_daily(tv_daily)
    tv = tv[tv[TV_DAILY_COLS].notna().all(axis=1)][TV_DAILY_COLS].copy()
    if daily.empty:
        return tv.sort_values(["symbol", "date"]).reset_index(drop=True)

    d = daily.copy()
    d["symbol"] = (
        d["symbol"].astype(str).str.strip().str.upper().str.removesuffix(".JK")
    )
    d["date"] = pd.to_datetime(d["date"]).dt.strftime("%Y-%m-%d")
    for col in ("open", "high", "low", "close", "volume", "adj_close"):
        if col not in d.columns:
            d[col] = np.nan
        d[col] = pd.to_numeric(d[col], errors="coerce")
    valid_factor = (
        d["adj_close"].notna()
        & (d["adj_close"] > 0)
        & d["close"].notna()
        & (d["close"] > 0)
    )
    factor = (d["adj_close"] / d["close"]).where(valid_factor, 1.0)
    adj = pd.DataFrame({"symbol": d["symbol"], "date": d["date"]})
    for col in _PRICE_COLS:
        adj[col] = d[col] * factor
    adj["volume"] = d["volume"] / factor
    adj = adj.dropna(subset=["symbol", "date", "close"])

    if tv.empty:
        return adj.sort_values(["symbol", "date"]).reset_index(drop=True)
    daily_keys = pd.MultiIndex.from_frame(adj[["symbol", "date"]])
    tv_mask = ~pd.MultiIndex.from_frame(tv[["symbol", "date"]]).isin(daily_keys)
    ref = pd.concat([tv[tv_mask], adj], ignore_index=True)
    return (
        ref.drop_duplicates(subset=["symbol", "date"], keep="last")
        .sort_values(["symbol", "date"])
        .reset_index(drop=True)
    )


def clean_intraday_bars(
    df: pd.DataFrame,
    daily_ref: pd.DataFrame | None = None,
    *,
    scale_tol: float = 0.015,
    min_scale_diff: float = 0.01,
) -> pd.DataFrame:
    """Clean intraday bars: drop weekend/zero-volume rows, Yahoo overlap, and repair scale glitches.

    A symbol-date whose aggregated OHLC is a uniform multiple of the cleaned
    daily OHLC (e.g. TV intraday double split adjustment) is rescaled to match
    the daily reference; volume is divided by the same scale so value is intact.
    Partial trading days that do not scale uniformly are left untouched.
    """
    if df.empty:
        return df.copy()
    out = df.copy()
    out["symbol"] = (
        out["symbol"].astype(str).str.strip().str.upper().str.removesuffix(".JK")
    )
    out["date"] = pd.to_datetime(out["date"]).dt.strftime("%Y-%m-%d")
    out = out[pd.to_datetime(out["date"]).dt.day_of_week < 5].copy()
    if "source" in out.columns:
        src = out["source"].astype(str)
        tv_symbols = set(out.loc[src.str.startswith("tradingview"), "symbol"])
        out = out[~((src.str.startswith("yahoo")) & out["symbol"].isin(tv_symbols))]
    vol = pd.to_numeric(out["volume"], errors="coerce").fillna(0.0)
    out = out[vol > 0].copy()
    out = out.sort_values(["symbol", "ts_utc"]).reset_index(drop=True)
    if out.empty or daily_ref is None or daily_ref.empty:
        return out

    agg = out.groupby(["symbol", "date"], as_index=False, sort=False).agg(
        _o=("open", "first"),
        _h=("high", "max"),
        _l=("low", "min"),
        _c=("close", "last"),
    )
    ref = daily_ref.copy()
    ref["symbol"] = (
        ref["symbol"].astype(str).str.strip().str.upper().str.removesuffix(".JK")
    )
    ref["date"] = pd.to_datetime(ref["date"]).dt.strftime("%Y-%m-%d")
    ref = ref[["symbol", "date", "open", "high", "low", "close"]].rename(
        columns={
            "open": "_ro",
            "high": "_rh",
            "low": "_rl",
            "close": "_rc",
        }
    )
    merged = agg.merge(ref, on=["symbol", "date"], how="inner")
    scale = merged["_rc"] / merged["_c"]
    ok = scale.notna() & (scale > 0) & ((scale - 1.0).abs() > min_scale_diff)
    for agg_col, ref_col in (
        ("_o", "_ro"),
        ("_h", "_rh"),
        ("_l", "_rl"),
        ("_c", "_rc"),
    ):
        ref_ok = (
            merged[ref_col].notna() & (merged[ref_col] > 0) & merged[agg_col].notna()
        )
        with np.errstate(invalid="ignore", divide="ignore"):
            rel = ((merged[agg_col] * scale - merged[ref_col]) / merged[ref_col]).abs()
        ok &= ref_ok | merged[ref_col].isna()
        ok &= ~ref_ok | (rel <= scale_tol)
    glitches = merged.loc[ok.fillna(False), ["symbol", "date"]].copy()
    glitches["_scale"] = scale.loc[ok.fillna(False)]
    if glitches.empty:
        return out

    out = out.merge(glitches, on=["symbol", "date"], how="left")
    mask = out["_scale"].notna()
    for col in _PRICE_COLS:
        out.loc[mask, col] = out.loc[mask, col] * out.loc[mask, "_scale"]
    out.loc[mask, "volume"] = out.loc[mask, "volume"] / out.loc[mask, "_scale"]
    out = out.drop(columns=["_scale"])
    return out.sort_values(["symbol", "ts_utc"]).reset_index(drop=True)
