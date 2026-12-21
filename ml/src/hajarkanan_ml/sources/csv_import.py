"""Robust importer for user-exported IDX Stock Summary CSV/JSON files.

Supports common IDX portal export column names (case-insensitive, punctuation-insensitive)
for OHLCV, official transaction Value, Frequency, ForeignBuy, ForeignSell, and Date.
Never fabricates missing fields: absent `frequency`/`foreign_buy`/`foreign_sell` stay NaN.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from hajarkanan_ml.idx_rules import is_regular_equity_symbol, normalize_symbol
from hajarkanan_ml.storage import BAR_COLUMNS, normalize_bars_df


def _norm_col(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(name).strip().lower())


_COLUMN_ALIASES: dict[str, list[str]] = {
    "symbol": ["stockcode", "code", "symbol", "ticker", "kode", "kodesaham", "emiten"],
    "name": ["stockname", "name", "namaperusahaan", "companyname"],
    "date": ["date", "tradingdate", "lasttradingdate", "tanggal", "tgl", "tradedate"],
    "open": ["openprice", "open", "openingprice", "hargaopen", "pembukaan"],
    "high": ["high", "highprice", "highest", "tertinggi"],
    "low": ["low", "lowprice", "lowest", "terendah"],
    "close": ["close", "closeprice", "closingprice", "penutupan", "last", "lastprice"],
    "prev_close": ["previous", "prevclose", "previousprice", "sebelumnya"],
    "volume": ["volume", "vol", "totalvolume", "regularvolume", "lembar"],
    "value_idr": ["value", "valueidr", "nilai", "totalvalue", "turnover"],
    "frequency": ["frequency", "freq", "frekuensi", "totalfrequency"],
    "foreign_buy": ["foreignbuy", "fbuy", "beliasing", "asbuy"],
    "foreign_sell": ["foreignsell", "fsell", "jualasing", "assell"],
    "remarks": ["remarks", "note", "notes", "notasi"],
}


def _map_columns(df: pd.DataFrame) -> dict[str, str]:
    normalized = {_norm_col(c): c for c in df.columns}
    mapping: dict[str, str] = {}
    for canonical, aliases in _COLUMN_ALIASES.items():
        for alias in aliases:
            if alias in normalized:
                mapping[canonical] = normalized[alias]
                break
    return mapping


def _parse_numeric(series: pd.Series) -> pd.Series:
    if pd.api.types.is_numeric_dtype(series):
        return pd.to_numeric(series, errors="coerce")
    cleaned = (
        series.astype(str)
        .str.strip()
        .str.replace(",", "", regex=False)
        .str.replace(" ", "", regex=False)
        .replace(
            {"": np.nan, "-": np.nan, "nan": np.nan, "None": np.nan, "null": np.nan}
        )
    )
    return pd.to_numeric(cleaned, errors="coerce")


def _extract_date_from_filename(path: Path) -> str | None:
    m = re.search(r"(20\d{2})[-_]?(\d{2})[-_]?(\d{2})", path.stem)
    if not m:
        return None
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"


def _load_tabular(path: Path) -> pd.DataFrame:
    suffix = path.suffix.lower()
    if suffix == ".json":
        with path.open("r", encoding="utf-8-sig") as fh:
            raw = json.load(fh)
        if isinstance(raw, dict):
            # Support IDX GetStockSummary envelope `{"data": [...]}`
            for key in ("data", "rows", "items", "results"):
                if isinstance(raw.get(key), list):
                    raw = raw[key]
                    break
        if not isinstance(raw, list):
            raise ValueError(f"Unsupported JSON structure in {path}")
        return pd.DataFrame(raw)
    if suffix in (".csv", ".tsv", ".txt"):
        sep = "\t" if suffix == ".tsv" else ","
        return pd.read_csv(path, sep=sep, encoding="utf-8-sig", low_memory=False)
    raise ValueError(f"Unsupported IDX import file type: {path.suffix}")


def parse_idx_summary_file(
    path: Path,
    *,
    default_date: str | None = None,
    filter_equities: bool = True,
) -> pd.DataFrame:
    """Parse one IDX Stock Summary CSV/JSON file into canonical bar schema."""
    return parse_idx_summary_df(
        _load_tabular(path),
        source_name=path.name,
        default_date=default_date,
        filter_equities=filter_equities,
    )


def parse_idx_summary_df(
    raw: pd.DataFrame,
    *,
    source_name: str = "idx_summary_df",
    default_date: str | None = None,
    filter_equities: bool = True,
) -> pd.DataFrame:
    """Parse an in-memory IDX Stock Summary table into canonical bar schema."""
    if raw.empty:
        return pd.DataFrame(columns=BAR_COLUMNS)

    colmap = _map_columns(raw)
    if "close" not in colmap:
        raise ValueError(
            f"File {source_name} missing required Close column. "
            f"Found columns: {list(raw.columns)}"
        )

    out = pd.DataFrame()
    if "symbol" in colmap:
        out["symbol"] = raw[colmap["symbol"]].astype(str).map(normalize_symbol)
    else:
        inferred_sym = normalize_symbol(Path(source_name).stem)
        if not is_regular_equity_symbol(inferred_sym):
            raise ValueError(
                f"File {source_name} missing StockCode/symbol column and filename is not a valid IDX equity code."
            )
        out["symbol"] = pd.Series([inferred_sym] * len(raw), index=raw.index)

    if "name" in colmap:
        names = raw[colmap["name"]].astype(str)
    else:
        names = pd.Series([""] * len(raw))

    if filter_equities:
        mask = [
            is_regular_equity_symbol(sym, instrument_name=nm)
            for sym, nm in zip(out["symbol"], names)
        ]
        keep = pd.Series(mask, index=raw.index)
        raw = raw.loc[keep].reset_index(drop=True)
        out = out.loc[keep].reset_index(drop=True)

    if out.empty:
        return pd.DataFrame(columns=BAR_COLUMNS)

    if "date" in colmap:
        dt = pd.to_datetime(raw[colmap["date"]], errors="coerce")
        if dt.isna().all():
            raise ValueError(
                f"Could not parse dates in column {colmap['date']!r} of {source_name}"
            )
        out["date"] = dt.dt.strftime("%Y-%m-%d")
    else:
        inferred = default_date or _extract_date_from_filename(Path(source_name))
        if not inferred:
            raise ValueError(
                f"File {source_name} has no Date column and date could not be inferred from filename. "
                "Pass --date YYYY-MM-DD."
            )
        out["date"] = inferred

    out["close"] = _parse_numeric(raw[colmap["close"]])
    out["open"] = (
        _parse_numeric(raw[colmap["open"]]) if "open" in colmap else out["close"]
    )
    out["high"] = (
        _parse_numeric(raw[colmap["high"]]) if "high" in colmap else out["close"]
    )
    out["low"] = _parse_numeric(raw[colmap["low"]]) if "low" in colmap else out["close"]
    # IDX sometimes exports OpenPrice=0 for unchanged/no-open; fill missing OHLC conservatively with close.
    for col in ("open", "high", "low"):
        out[col] = out[col].where(out[col].notna() & (out[col] > 0), out["close"])

    out["adj_close"] = out["close"]
    out["volume"] = (
        _parse_numeric(raw[colmap["volume"]]).fillna(0.0) if "volume" in colmap else 0.0
    )

    if "value_idr" in colmap:
        out["value_idr"] = _parse_numeric(raw[colmap["value_idr"]])
        out["value_source"] = np.where(
            out["value_idr"].notna(), "idx_official", "unknown"
        )
    else:
        out["value_idr"] = np.nan
        out["value_source"] = "unknown"

    out["frequency"] = (
        _parse_numeric(raw[colmap["frequency"]]) if "frequency" in colmap else np.nan
    )
    out["foreign_buy"] = (
        _parse_numeric(raw[colmap["foreign_buy"]])
        if "foreign_buy" in colmap
        else np.nan
    )
    out["foreign_sell"] = (
        _parse_numeric(raw[colmap["foreign_sell"]])
        if "foreign_sell" in colmap
        else np.nan
    )

    both_foreign = out["foreign_buy"].notna() & out["foreign_sell"].notna()
    out["foreign_net"] = np.where(
        both_foreign, out["foreign_buy"] - out["foreign_sell"], np.nan
    )
    out["foreign_available"] = both_foreign
    out["frequency_available"] = out["frequency"].notna()
    out["data_source"] = "idx_import"
    out["is_suspended"] = (
        (out["volume"] <= 0) | out["close"].isna() | (out["close"] <= 0)
    )

    return normalize_bars_df(out)


def import_idx_summary_path(
    source_path: Path,
    out_dir: Path,
    *,
    default_date: str | None = None,
    filter_equities: bool = True,
) -> dict[str, Any]:
    """Import a single CSV/JSON file or all CSV/JSON files inside a directory."""
    out_dir.mkdir(parents=True, exist_ok=True)
    if source_path.is_dir():
        files = sorted(
            p
            for p in source_path.iterdir()
            if p.is_file() and p.suffix.lower() in (".csv", ".tsv", ".json")
        )
    elif source_path.is_file():
        files = [source_path]
    else:
        raise FileNotFoundError(f"IDX import path not found: {source_path}")

    frames: list[pd.DataFrame] = []
    imported_files: list[str] = []
    for f in files:
        df = parse_idx_summary_file(
            f, default_date=default_date, filter_equities=filter_equities
        )
        if not df.empty:
            frames.append(df)
            imported_files.append(f.name)

    if not frames:
        return {
            "files_scanned": len(files),
            "files_imported": 0,
            "rows_imported": 0,
            "symbols": 0,
        }

    combined = normalize_bars_df(pd.concat(frames, ignore_index=True))
    target = out_dir / "idx_summary_merged.parquet"
    if target.exists():
        prev = pd.read_parquet(target)
        combined = normalize_bars_df(pd.concat([prev, combined], ignore_index=True))
    combined.to_parquet(target, index=False, compression="zstd")

    return {
        "files_scanned": len(files),
        "files_imported": len(imported_files),
        "imported_files": imported_files,
        "rows_imported": len(combined),
        "symbols": int(combined["symbol"].nunique()),
        "foreign_available_pct": float(combined["foreign_available"].mean() * 100.0),
        "frequency_available_pct": float(
            combined["frequency_available"].mean() * 100.0
        ),
        "output_parquet": str(target),
    }
