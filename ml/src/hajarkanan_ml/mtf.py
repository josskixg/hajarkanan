"""Multi-timeframe intraday fetcher, session-aware resampler, and incremental Parquet store."""

from __future__ import annotations

import concurrent.futures as cf
import logging
import time
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd

from hajarkanan_ml.config import Settings
from hajarkanan_ml.price_adjust import (
    build_daily_reference,
    clean_intraday_bars,
    load_tv_daily_reference,
)
from hajarkanan_ml.sources.tradingview_intraday import fetch_tv_intraday_bars
from hajarkanan_ml.sources.yahoo_intraday import (
    INTRADAY_COLS,
    fetch_yahoo_intraday_symbol,
)
from hajarkanan_ml.sources.yahoo_intraday import (
    parse_yahoo_intraday as parse_yahoo_intraday,
)
from hajarkanan_ml.storage import write_json_atomic

logger = logging.getLogger(__name__)

WIB = timezone(timedelta(hours=7))

# Yahoo Finance free API maximum verified lookback windows (fallback only).
INTRADAY_SPECS: dict[str, tuple[str, str]] = {
    "1m": ("1m", "7d"),
    "5m": ("5m", "60d"),
    "15m": ("15m", "60d"),
    "30m": ("30m", "60d"),
    "1h": ("60m", "730d"),
}


def resample_4h_idx(df_1h: pd.DataFrame) -> pd.DataFrame:
    """Resample 1H bars into IDX session-aware 4H bars (S1 < 13:00 WIB, S2 >= 13:00 WIB)."""
    if df_1h.empty:
        return pd.DataFrame(columns=INTRADAY_COLS)
    work = df_1h.copy().sort_values(["symbol", "ts_utc"])
    hours = work["dt_wib"].str.slice(11, 13).astype(int)
    work["session"] = np.where(hours < 13, "S1", "S2")

    agg = work.groupby(["symbol", "date", "session"], sort=True, as_index=False).agg(
        ts_utc=("ts_utc", "first"),
        dt_wib=("dt_wib", "first"),
        open=("open", "first"),
        high=("high", "max"),
        low=("low", "min"),
        close=("close", "last"),
        volume=("volume", "sum"),
        value_idr=("value_idr", "sum"),
    )
    agg["source"] = "resampled_4h_from_1h"
    return agg[INTRADAY_COLS].sort_values(["symbol", "ts_utc"]).reset_index(drop=True)


def resample_daily_period(df_1d: pd.DataFrame, period: str) -> pd.DataFrame:
    """Resample 1D curated bars into '1w' (ISO week) or '1mo' (calendar month)."""
    cols = [
        "symbol",
        "date",
        "open",
        "high",
        "low",
        "close",
        "adj_close",
        "volume",
        "value_idr",
        "source",
    ]
    if df_1d.empty:
        return pd.DataFrame(columns=cols)
    work = df_1d.copy()
    dt = pd.to_datetime(work["date"])
    if period == "1w":
        iso = dt.dt.isocalendar()
        work["bucket"] = iso.year.astype(str) + "-W" + iso.week.astype(str).str.zfill(2)
    elif period == "1mo":
        work["bucket"] = dt.dt.strftime("%Y-%m")
    else:
        raise ValueError(f"Unsupported period: {period}")

    work = work.sort_values(["symbol", "date"])
    adj_col = "adj_close" if "adj_close" in work.columns else "close"
    agg = work.groupby(["symbol", "bucket"], sort=True, as_index=False).agg(
        date=("date", "last"),
        open=("open", "first"),
        high=("high", "max"),
        low=("low", "min"),
        close=("close", "last"),
        adj_close=(adj_col, "last"),
        volume=("volume", "sum"),
        value_idr=("value_idr", "sum"),
    )
    agg["source"] = f"resampled_{period}_from_1d"
    return agg[cols].sort_values(["symbol", "date"]).reset_index(drop=True)


def drop_zero_volume_bars(df: pd.DataFrame) -> pd.DataFrame:
    """Drop zero-volume intraday bars (Yahoo gap artifacts; no trades => no bar)."""
    if df.empty:
        return df.reset_index(drop=True)
    return df[df["volume"].fillna(0) > 0].reset_index(drop=True)


def merge_dedup_bars(
    existing: pd.DataFrame, incoming: pd.DataFrame, key_cols: list[str]
) -> pd.DataFrame:
    """Merge existing and incoming bars keeping fresher incoming values on key overlap."""
    if existing.empty:
        return (
            incoming.sort_values(key_cols).reset_index(drop=True)
            if not incoming.empty
            else existing
        )
    if incoming.empty:
        return existing.sort_values(key_cols).reset_index(drop=True)
    combined = pd.concat([existing, incoming], ignore_index=True)
    return (
        combined.drop_duplicates(subset=key_cols, keep="last")
        .sort_values(key_cols)
        .reset_index(drop=True)
    )


def clean_1h_with_daily_reference(
    df_1h: pd.DataFrame, settings: Settings
) -> pd.DataFrame:
    """Apply Yahoo-overlap removal and daily-reference scale repair to 1H bars."""
    daily = (
        pd.read_parquet(settings.bars_parquet)
        if settings.bars_parquet.exists()
        else pd.DataFrame()
    )
    tv_daily = load_tv_daily_reference(settings.raw_tv_daily_dir)
    ref = build_daily_reference(daily, tv_daily)
    return clean_intraday_bars(df_1h, ref)


def _write_parquet_atomic(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".parquet.tmp")
    df.to_parquet(tmp, index=False)
    tmp.replace(path)


def _summarize_df(
    name: str,
    df: pd.DataFrame,
    failed: dict[str, str],
    date_col: str,
    ts_col: str | None,
) -> dict[str, Any]:
    if df.empty:
        return {
            "timeframe": name,
            "rows": 0,
            "symbols": 0,
            "min": None,
            "max": None,
            "failed_count": len(failed),
        }
    col = ts_col if ts_col and ts_col in df.columns else date_col
    return {
        "timeframe": name,
        "rows": len(df),
        "symbols": int(df["symbol"].nunique()),
        "min": str(df[col].min()),
        "max": str(df[col].max()),
        "failed_count": len(failed),
    }


def _register_duckdb_views(
    duckdb_path: Path, curated_dir: Path, names: list[str]
) -> None:
    duckdb_path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(duckdb_path))
    try:
        for name in names:
            p = curated_dir / f"bars_{name}.parquet"
            if p.exists():
                escaped = str(p).replace("\\", "/").replace("'", "''")
                con.execute(
                    f"CREATE OR REPLACE VIEW bars_{name} AS SELECT * FROM read_parquet('{escaped}')"
                )
    finally:
        con.close()


def run_mtf_pipeline(
    symbols: list[str],
    settings: Settings,
    timeframes: list[str] | None = None,
    workers: int = 6,
) -> dict[str, Any]:
    """Fetch requested intraday timeframes incrementally, resample 4H/1W/1mo, and update DuckDB views."""
    chosen = [tf.lower() for tf in (timeframes or list(INTRADAY_SPECS.keys()))]
    for tf in chosen:
        if tf not in INTRADAY_SPECS:
            raise ValueError(
                f"Unsupported intraday timeframe '{tf}'. Valid: {sorted(INTRADAY_SPECS)}"
            )

    curated_dir = settings.curated_dir
    summaries: list[dict[str, Any]] = []
    all_views: list[str] = []
    df_1h_cur: pd.DataFrame | None = None

    for tf in chosen:
        yahoo_iv, yahoo_rng = INTRADAY_SPECS[tf]
        t0 = time.time()
        tv_df, tv_failed = fetch_tv_intraday_bars(symbols, tf, workers=workers)
        parts: list[pd.DataFrame] = [tv_df] if not tv_df.empty else []
        failed = {code: f"tradingview:{err}" for code, err in tv_failed.items()}
        if tv_failed:
            with cf.ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
                futs = [
                    ex.submit(fetch_yahoo_intraday_symbol, s, yahoo_iv, yahoo_rng, tf)
                    for s in tv_failed
                ]
                for fut in cf.as_completed(futs):
                    code, df_one, err = fut.result()
                    if err is None and not df_one.empty:
                        parts.append(df_one)
                        failed.pop(code, None)
                    else:
                        failed[code] = f"tradingview+yahoo:{err or 'empty'}"
        incoming = (
            pd.concat(parts, ignore_index=True)
            if parts
            else pd.DataFrame(columns=INTRADAY_COLS)
        )
        incoming = drop_zero_volume_bars(incoming)
        out_path = curated_dir / f"bars_{tf}.parquet"
        existing = (
            pd.read_parquet(out_path)
            if out_path.exists()
            else pd.DataFrame(columns=INTRADAY_COLS)
        )
        existing = drop_zero_volume_bars(existing)
        merged = merge_dedup_bars(existing, incoming, ["symbol", "ts_utc"])
        if tf == "1h":
            merged = clean_1h_with_daily_reference(merged, settings)
        _write_parquet_atomic(merged, out_path)
        all_views.append(tf)
        if tf == "1h":
            df_1h_cur = merged
        s = _summarize_df(tf, merged, failed, "date", "dt_wib")
        s["elapsed_sec"] = round(time.time() - t0, 1)
        s["yahoo_range"] = yahoo_rng
        if not incoming.empty:
            s["incoming_sources"] = {
                str(k): int(v) for k, v in incoming["source"].value_counts().items()
            }
        if failed:
            s["failed_sample"] = dict(list(failed.items())[:10])
        summaries.append(s)
        logger.warning(
            "MTF %s: rows=%s symbols=%s failed=%s (%.1fs)",
            tf,
            s["rows"],
            s["symbols"],
            len(failed),
            s["elapsed_sec"],
        )

    # Resample 4H from 1H (existing or freshly fetched).
    p1h = curated_dir / "bars_1h.parquet"
    if df_1h_cur is None and p1h.exists():
        df_1h_cur = pd.read_parquet(p1h)
    if df_1h_cur is not None and not df_1h_cur.empty:
        df_4h = resample_4h_idx(df_1h_cur)
        _write_parquet_atomic(df_4h, curated_dir / "bars_4h.parquet")
        all_views.append("4h")
        summaries.append(_summarize_df("4h", df_4h, {}, "date", "dt_wib"))

    # Resample 1W and 1mo locally from 1D curated bars (0 network calls).
    p1d = curated_dir / "bars_daily.parquet"
    if p1d.exists():
        df_1d = pd.read_parquet(p1d)
        for period in ("1w", "1mo"):
            df_p = resample_daily_period(df_1d, period)
            _write_parquet_atomic(df_p, curated_dir / f"bars_{period}.parquet")
            all_views.append(period)
            summaries.append(_summarize_df(period, df_p, {}, "date", None))

    _register_duckdb_views(settings.duckdb_path, curated_dir, all_views)
    report = {
        "generated_at": datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "symbols_requested": len(symbols),
        "note": "TradingView websocket supplies the maximum history permitted by server plan/retention limits (anonymous caps are time-based per timeframe; earlier response stops at data_completed=limit); Yahoo Finance is the fallback. Re-run daily to keep bars fresh.",
        "timeframes": summaries,
    }
    write_json_atomic(settings.export_dir / "mtf_status.json", report)
    return report
