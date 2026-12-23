"""Data pipeline CLI command handlers (probe, fetch, import, build, export)."""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

import pandas as pd

from hajarkanan_ml.config import Settings
from hajarkanan_ml.features import (
    build_features,
    export_feature_snapshot,
    export_stock_histories,
)
from hajarkanan_ml.sources.csv_import import import_idx_summary_path
from hajarkanan_ml.sources.idx import probe_idx
from hajarkanan_ml.sources.symbols import VERIFIED_IDX_LIQUID_STARTER, resolve_symbols
from hajarkanan_ml.sources.yahoo import fetch_many_to_parquet, probe_yahoo
from hajarkanan_ml.status import update_pipeline_status
from hajarkanan_ml.storage import (
    load_curated_bars,
    rebuild_curated_bars,
    save_features_to_storage,
    save_universe_to_storage,
)
from hajarkanan_ml.universe import (
    compute_point_in_time_universe,
    extract_latest_universe,
)

logger = logging.getLogger("hajarkanan_ml")


def build_universe_and_save(settings: Settings) -> pd.DataFrame:
    bars = load_curated_bars(settings)
    if bars.empty:
        raise RuntimeError(
            "No curated bars found. Run `fetch` or `import-idx-csv` first."
        )
    annotated = compute_point_in_time_universe(
        bars,
        min_median_value_idr=settings.min_median_value_idr,
        window_days=settings.liquidity_window_days,
    )
    save_universe_to_storage(settings, extract_latest_universe(annotated))
    return annotated


def cmd_probe_sources(settings: Settings, _args: argparse.Namespace) -> int:
    sources = [probe_yahoo(), probe_idx()]
    print(
        json.dumps(
            update_pipeline_status(
                settings, last_step="probe-sources", sources=sources
            ),
            indent=2,
        )
    )
    return 0


def cmd_fetch(settings: Settings, args: argparse.Namespace) -> int:
    settings.ensure_dirs()
    sources = [probe_yahoo(), probe_idx()]
    if args.starter:
        symbols, origin = list(VERIFIED_IDX_LIQUID_STARTER), "verified_starter_list"
    else:
        symbols, origin = resolve_symbols(
            symbols_arg=args.symbols,
            symbols_file=Path(args.symbols_file)
            if args.symbols_file
            else settings.symbols_file,
            try_idx_public=True,
            fallback_existing_dir=settings.raw_yahoo_dir,
        )
    years = args.years if args.years is not None else settings.history_years
    delay = args.delay if args.delay is not None else settings.yahoo_delay_sec
    logger.info(
        "Fetching %d symbols (%s) for %d years from Yahoo Finance...",
        len(symbols),
        origin,
        years,
    )
    fetch_summary = fetch_many_to_parquet(
        symbols, settings.raw_yahoo_dir, years=years, delay_sec=delay
    )
    merged = rebuild_curated_bars(settings)
    warnings = (
        [
            (
                f"Failed fetching {len(fetch_summary['failed'])} symbols: "
                f"{sorted(fetch_summary['failed'].keys())[:10]}"
            )
        ]
        if fetch_summary["failed"]
        else []
    )
    status = update_pipeline_status(
        settings, last_step="fetch", sources=sources, extra_warnings=warnings
    )
    print(
        json.dumps(
            {
                "origin": origin,
                "fetch": fetch_summary,
                "curated_rows": len(merged),
                "status": status,
            },
            indent=2,
        )
    )
    return 0 if fetch_summary["fetched"] > 0 else 1


def cmd_import_idx_csv(settings: Settings, args: argparse.Namespace) -> int:
    settings.ensure_dirs()
    src_path = Path(args.path) if args.path else settings.idx_summary_imports_dir
    import_summary = import_idx_summary_path(
        src_path,
        settings.raw_idx_dir,
        default_date=args.date,
        filter_equities=not args.include_non_equity,
    )
    merged = rebuild_curated_bars(settings)
    status = update_pipeline_status(settings, last_step="import-idx-csv")
    print(
        json.dumps(
            {"import": import_summary, "curated_rows": len(merged), "status": status},
            indent=2,
        )
    )
    return 0


def cmd_build_universe(settings: Settings, _args: argparse.Namespace) -> int:
    annotated = build_universe_and_save(settings)
    status = update_pipeline_status(settings, last_step="build-universe")
    print(
        json.dumps(
            {
                "rows": len(annotated),
                "liquid_rows": int(annotated["in_liquid_universe"].sum()),
                "latest_liquid_symbols": status["liquid_symbols"],
            },
            indent=2,
        )
    )
    return 0


def cmd_build_features(settings: Settings, args: argparse.Namespace) -> int:
    annotated = build_universe_and_save(settings)
    features_df = build_features(annotated)
    save_features_to_storage(settings, features_df)
    snap = export_feature_snapshot(
        features_df, settings, snapshot_days=args.snapshot_days
    )
    stock_files = export_stock_histories(
        features_df, settings, max_bars_per_symbol=args.stock_bars
    )
    status = update_pipeline_status(settings, last_step="build-features")
    print(
        json.dumps(
            {
                "features_rows": len(features_df),
                "snapshot_as_of": snap["as_of_date"],
                "snapshot_rows": len(snap["rows"]),
                "stock_files_exported": stock_files,
                "status": status,
            },
            indent=2,
        )
    )
    return 0


def cmd_export_snapshot(settings: Settings, args: argparse.Namespace) -> int:
    if not settings.features_parquet.exists():
        raise RuntimeError(
            f"Missing {settings.features_parquet}. Run `build-features` first."
        )
    features_df = pd.read_parquet(settings.features_parquet)
    snap = export_feature_snapshot(
        features_df, settings, snapshot_days=args.snapshot_days
    )
    stock_files = export_stock_histories(
        features_df, settings, max_bars_per_symbol=args.stock_bars
    )
    update_pipeline_status(settings, last_step="export-snapshot")
    print(
        json.dumps(
            {
                "snapshot_as_of": snap["as_of_date"],
                "snapshot_rows": len(snap["rows"]),
                "stock_files_exported": stock_files,
            },
            indent=2,
        )
    )
    return 0


def cmd_fetch_mtf(settings: Settings, args: argparse.Namespace) -> int:
    from hajarkanan_ml.mtf import run_mtf_pipeline

    if args.starter:
        symbols, origin = list(VERIFIED_IDX_LIQUID_STARTER), "verified_starter_list"
    else:
        symbols, origin = resolve_symbols(
            symbols_arg=args.symbols,
            symbols_file=Path(args.symbols_file)
            if args.symbols_file
            else settings.symbols_file,
            try_idx_public=False,
            fallback_existing_dir=settings.raw_yahoo_dir,
        )
    tfs = (
        [t.strip().lower() for t in args.timeframes.split(",") if t.strip()]
        if args.timeframes
        else None
    )
    report = run_mtf_pipeline(symbols, settings, timeframes=tfs, workers=args.workers)
    report["origin"] = origin
    print(json.dumps(report, indent=2))
    return 0
