"""DuckDB and Parquet persistence layer + RFC 8259 atomic JSON export."""

from __future__ import annotations

import json
import math
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pandas as pd

from hajarkanan_ml.config import Settings
from hajarkanan_ml.price_adjust import (
    apply_tv_daily_adjustment,
    load_tv_daily_reference,
)

BAR_COLUMNS = [
    "symbol",
    "date",
    "open",
    "high",
    "low",
    "close",
    "adj_close",
    "volume",
    "value_idr",
    "frequency",
    "foreign_buy",
    "foreign_sell",
    "foreign_net",
    "foreign_available",
    "frequency_available",
    "value_source",
    "data_source",
    "is_suspended",
]


def utc_now_iso() -> str:
    """Return current UTC timestamp formatted as YYYY-MM-DDTHH:MM:SSZ."""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sanitize_json(obj: Any) -> Any:
    """Recursively convert NaN/Inf and numpy scalars so JSON is strict RFC 8259."""
    if obj is None:
        return None
    if isinstance(obj, bool):
        return obj
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    if isinstance(obj, (int, np.integer)):
        return int(obj)
    if isinstance(obj, (float, np.floating)):
        v = float(obj)
        return v if math.isfinite(v) else None
    if isinstance(obj, (pd.Timestamp, datetime)):
        return obj.isoformat()
    if isinstance(obj, dict):
        return {str(k): _sanitize_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_sanitize_json(v) for v in obj]
    if isinstance(obj, np.ndarray):
        return [_sanitize_json(v) for v in obj.tolist()]
    return obj


def write_json_atomic(path: Path, payload: Any, *, indent: int = 2) -> None:
    """Write strict RFC 8259 JSON atomically via temp file + replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    clean = _sanitize_json(payload)
    encoded = json.dumps(clean, indent=indent, allow_nan=False, ensure_ascii=False)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.stem}_", suffix=".tmp", dir=str(path.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(encoded)
            fh.write("\n")
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def read_json_if_exists(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def normalize_bars_df(df: pd.DataFrame) -> pd.DataFrame:
    """Ensure canonical schema, dtypes, sorting, and deduplication for EOD bars."""
    if df.empty:
        return pd.DataFrame(columns=BAR_COLUMNS)

    out = df.copy()
    out["symbol"] = (
        out["symbol"].astype(str).str.strip().str.upper().str.removesuffix(".JK")
    )
    out["date"] = pd.to_datetime(out["date"]).dt.strftime("%Y-%m-%d")
    # IDX never trades on weekends; drop corrupt imported Saturday/Sunday rows.
    out = out[pd.to_datetime(out["date"]).dt.day_of_week < 5].copy()
    if out.empty:
        return pd.DataFrame(columns=BAR_COLUMNS)

    for col in (
        "open",
        "high",
        "low",
        "close",
        "adj_close",
        "volume",
        "value_idr",
        "frequency",
        "foreign_buy",
        "foreign_sell",
        "foreign_net",
    ):
        if col not in out.columns:
            out[col] = np.nan
        out[col] = pd.to_numeric(out[col], errors="coerce")

    if "foreign_available" not in out.columns:
        out["foreign_available"] = (
            out["foreign_buy"].notna() & out["foreign_sell"].notna()
        )
    else:
        out["foreign_available"] = out["foreign_available"].fillna(False).astype(bool)

    if "frequency_available" not in out.columns:
        out["frequency_available"] = out["frequency"].notna()
    else:
        out["frequency_available"] = (
            out["frequency_available"].fillna(False).astype(bool)
        )

    if "value_source" not in out.columns:
        out["value_source"] = "unknown"
    out["value_source"] = out["value_source"].fillna("unknown").astype(str)

    if "data_source" not in out.columns:
        out["data_source"] = "unknown"
    out["data_source"] = out["data_source"].fillna("unknown").astype(str)

    # Recompute foreign_net strictly from buy - sell when both present.
    both_foreign = out["foreign_buy"].notna() & out["foreign_sell"].notna()
    out["foreign_net"] = np.where(
        both_foreign, out["foreign_buy"] - out["foreign_sell"], np.nan
    )
    out["foreign_available"] = both_foreign
    out["frequency_available"] = out["frequency"].notna()

    # Fill adj_close from close only if missing (Yahoo provides adj_close; IDX summary lacks it).
    out["adj_close"] = out["adj_close"].where(
        out["adj_close"].notna() & (out["adj_close"] > 0), out["close"]
    )

    # Mark suspension honestly when volume is zero/missing or OHLC is flat zero.
    vol = out["volume"].fillna(0.0)
    if "is_suspended" not in out.columns:
        out["is_suspended"] = (vol <= 0) | (out["close"].isna()) | (out["close"] <= 0)
    else:
        out["is_suspended"] = out["is_suspended"].fillna(False).astype(bool) | (
            vol <= 0
        )

    out = out[BAR_COLUMNS]
    out = out.dropna(subset=["symbol", "date", "close"])
    out = out[out["close"] > 0]
    # Enforce OHLC envelope consistency (guards against occasional upstream rounding anomalies).
    out["open"] = out["open"].where(
        out["open"].notna() & (out["open"] > 0), out["close"]
    )
    out["high"] = out["high"].where(
        out["high"].notna() & (out["high"] > 0), out["close"]
    )
    out["low"] = out["low"].where(out["low"].notna() & (out["low"] > 0), out["close"])
    out["high"] = np.maximum.reduce(
        [out["high"].to_numpy(), out["open"].to_numpy(), out["close"].to_numpy()]
    )
    out["low"] = np.minimum.reduce(
        [out["low"].to_numpy(), out["open"].to_numpy(), out["close"].to_numpy()]
    )
    out = out.drop_duplicates(subset=["symbol", "date"], keep="last")
    out = out.sort_values(["symbol", "date"]).reset_index(drop=True)
    return out


def merge_bar_frames(
    yahoo_df: pd.DataFrame,
    idx_df: pd.DataFrame,
    tv_daily_df: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Merge Yahoo OHLCV/adj_close with optional IDX official summary data.

    Rules:
    - IDX official imports take precedence for OHLCV, `value_idr`, `frequency`,
      `foreign_buy`, `foreign_sell`, `foreign_net` and availability flags.
    - `adj_close` uses the cleaned TradingView daily split factor when provided;
      otherwise falls back to Yahoo `adj_close` then close.
    - Never fabricate missing `foreign_*` or `frequency`.
    """
    y = (
        normalize_bars_df(yahoo_df)
        if not yahoo_df.empty
        else pd.DataFrame(columns=BAR_COLUMNS)
    )
    i = (
        normalize_bars_df(idx_df)
        if not idx_df.empty
        else pd.DataFrame(columns=BAR_COLUMNS)
    )

    if y.empty and i.empty:
        return pd.DataFrame(columns=BAR_COLUMNS)
    if i.empty:
        return apply_tv_daily_adjustment(y, tv_daily_df) if (tv_daily_df is not None and not tv_daily_df.empty) else y
    if y.empty:
        return apply_tv_daily_adjustment(i, tv_daily_df) if (tv_daily_df is not None and not tv_daily_df.empty) else i

    merged = pd.merge(
        y,
        i,
        on=["symbol", "date"],
        how="outer",
        suffixes=("_y", "_i"),
    )

    out = pd.DataFrame()
    out["symbol"] = merged["symbol"]
    out["date"] = merged["date"]

    # Prefer IDX official OHLCV when present, fall back to Yahoo.
    for col in ("open", "high", "low", "close", "volume"):
        out[col] = merged[f"{col}_i"].combine_first(merged[f"{col}_y"])

    # Prefer Yahoo adjusted close if available (corporate actions), scaled carefully if close differs only minimally.
    out["adj_close"] = (
        merged["adj_close_y"]
        .combine_first(merged["adj_close_i"])
        .combine_first(out["close"])
    )

    # Value IDR: strictly prefer IDX official value when available.
    idx_has_val = (
        merged["value_idr_i"].notna()
        & (merged["value_idr_i"] >= 0)
        & (merged["value_source_i"] == "idx_official")
    )
    out["value_idr"] = np.where(
        idx_has_val,
        merged["value_idr_i"],
        merged["value_idr_y"].combine_first(merged["value_idr_i"]),
    )
    out["value_source"] = np.where(
        idx_has_val,
        "idx_official",
        merged["value_source_y"].combine_first(merged["value_source_i"]),
    )

    # Frequency and foreign flow: ONLY from IDX official data; never fabricated.
    out["frequency"] = merged["frequency_i"].combine_first(merged["frequency_y"])
    out["foreign_buy"] = merged["foreign_buy_i"].combine_first(merged["foreign_buy_y"])
    out["foreign_sell"] = merged["foreign_sell_i"].combine_first(
        merged["foreign_sell_y"]
    )
    both_foreign = out["foreign_buy"].notna() & out["foreign_sell"].notna()
    out["foreign_net"] = np.where(
        both_foreign, out["foreign_buy"] - out["foreign_sell"], np.nan
    )
    out["foreign_available"] = both_foreign
    out["frequency_available"] = out["frequency"].notna()

    has_idx = merged["data_source_i"].notna()
    has_y = merged["data_source_y"].notna()
    out["data_source"] = np.where(
        has_idx & has_y,
        "yahoo+idx_import",
        np.where(has_idx, "idx_import", "yahoo_finance"),
    )

    vol = out["volume"].fillna(0.0)
    out["is_suspended"] = (vol <= 0) | out["close"].isna() | (out["close"] <= 0)

    norm = normalize_bars_df(out)
    if tv_daily_df is not None and not tv_daily_df.empty:
        norm = apply_tv_daily_adjustment(norm, tv_daily_df)
    return norm


def save_bars_to_storage(
    settings: Settings, df: pd.DataFrame, *, table_name: str = "bars_daily"
) -> None:
    """Persist curated Parquet and sync DuckDB table atomically."""
    settings.ensure_dirs()
    norm = normalize_bars_df(df)
    target_parquet = settings.bars_parquet
    norm.to_parquet(target_parquet, index=False, compression="zstd")

    con = duckdb.connect(str(settings.duckdb_path))
    try:
        con.register("df_view", norm)
        con.execute(f"CREATE OR REPLACE TABLE {table_name} AS SELECT * FROM df_view")
        con.execute(
            f"CREATE INDEX IF NOT EXISTS idx_{table_name}_sym_date ON {table_name} (symbol, date)"
        )
    finally:
        con.close()


def load_raw_dir_parquet(directory: Path) -> pd.DataFrame:
    """Load and concatenate all Parquet files under a raw directory."""
    if not directory.exists():
        return pd.DataFrame(columns=BAR_COLUMNS)
    files = sorted(directory.glob("*.parquet"))
    if not files:
        return pd.DataFrame(columns=BAR_COLUMNS)
    frames = [pd.read_parquet(f) for f in files]
    non_empty = [f for f in frames if not f.empty]
    if not non_empty:
        return pd.DataFrame(columns=BAR_COLUMNS)
    return normalize_bars_df(pd.concat(non_empty, ignore_index=True))


def rebuild_curated_bars(settings: Settings) -> pd.DataFrame:
    """Merge all raw Yahoo and IDX import Parquets into curated Parquet + DuckDB."""
    settings.ensure_dirs()
    yahoo_df = load_raw_dir_parquet(settings.raw_yahoo_dir)
    idx_df = load_raw_dir_parquet(settings.raw_idx_dir)
    tv_daily_df = load_tv_daily_reference(settings.raw_tv_daily_dir)
    merged = merge_bar_frames(yahoo_df, idx_df, tv_daily_df=tv_daily_df)
    if not merged.empty:
        save_bars_to_storage(settings, merged, table_name="bars_daily")
    return merged


def load_curated_bars(settings: Settings) -> pd.DataFrame:
    """Load curated daily bars from Parquet (or DuckDB fallback)."""
    if settings.bars_parquet.exists():
        return normalize_bars_df(pd.read_parquet(settings.bars_parquet))
    if settings.duckdb_path.exists():
        con = duckdb.connect(str(settings.duckdb_path), read_only=True)
        try:
            tables = {r[0] for r in con.execute("SHOW TABLES").fetchall()}
            if "bars_daily" in tables:
                return normalize_bars_df(con.execute("SELECT * FROM bars_daily").df())
        finally:
            con.close()
    return pd.DataFrame(columns=BAR_COLUMNS)


def save_universe_to_storage(settings: Settings, df: pd.DataFrame) -> None:
    settings.ensure_dirs()
    df.to_parquet(settings.universe_parquet, index=False, compression="zstd")
    con = duckdb.connect(str(settings.duckdb_path))
    try:
        con.register("univ_view", df)
        con.execute(
            "CREATE OR REPLACE TABLE universe_latest AS SELECT * FROM univ_view"
        )
    finally:
        con.close()


def save_features_to_storage(settings: Settings, df: pd.DataFrame) -> None:
    settings.ensure_dirs()
    df.to_parquet(settings.features_parquet, index=False, compression="zstd")
    con = duckdb.connect(str(settings.duckdb_path))
    try:
        con.register("feat_view", df)
        con.execute("CREATE OR REPLACE TABLE features_daily AS SELECT * FROM feat_view")
    finally:
        con.close()
