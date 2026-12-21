"""Daily pipeline, training, and ONNX export CLI command handlers."""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

import pandas as pd

from hajarkanan_ml.cli_commands import build_universe_and_save
from hajarkanan_ml.config import Settings
from hajarkanan_ml.features import (
    build_features,
    export_feature_snapshot,
    export_stock_histories,
)
from hajarkanan_ml.models import export_saved_bundle, train_and_evaluate
from hajarkanan_ml.sources.csv_import import import_idx_summary_path
from hajarkanan_ml.sources.idx import probe_idx
from hajarkanan_ml.sources.symbols import resolve_symbols
from hajarkanan_ml.sources.yahoo import fetch_many_to_parquet, probe_yahoo
from hajarkanan_ml.status import update_pipeline_status
from hajarkanan_ml.storage import (
    rebuild_curated_bars,
    save_features_to_storage,
)

logger = logging.getLogger("hajarkanan_ml")


def cmd_daily(settings: Settings, args: argparse.Namespace) -> int:
    settings.ensure_dirs()
    sources = [probe_yahoo(), probe_idx()]
    warnings: list[str] = []
    if not args.skip_fetch:
        symbols, origin = resolve_symbols(
            symbols_arg=args.symbols,
            symbols_file=Path(args.symbols_file)
            if args.symbols_file
            else settings.symbols_file,
            try_idx_public=True,
            fallback_existing_dir=settings.raw_yahoo_dir,
        )
        logger.info("Daily refresh for %d symbols (%s)", len(symbols), origin)
        fetch_summary = fetch_many_to_parquet(
            symbols,
            settings.raw_yahoo_dir,
            years=args.years or settings.history_years,
            delay_sec=args.delay
            if args.delay is not None
            else settings.yahoo_delay_sec,
        )
        if fetch_summary["failed"]:
            warnings.append(f"Failed fetching {len(fetch_summary['failed'])} symbols")

    if settings.idx_summary_imports_dir.exists():
        import_files = [
            p
            for p in settings.idx_summary_imports_dir.iterdir()
            if p.is_file() and p.suffix.lower() in (".csv", ".tsv", ".json")
        ]
        if import_files:
            import_idx_summary_path(
                settings.idx_summary_imports_dir, settings.raw_idx_dir
            )

    rebuild_curated_bars(settings)
    features_df = build_features(build_universe_and_save(settings))
    save_features_to_storage(settings, features_df)
    snap = export_feature_snapshot(
        features_df, settings, snapshot_days=args.snapshot_days
    )
    stock_files = export_stock_histories(
        features_df, settings, max_bars_per_symbol=args.stock_bars
    )
    train_out = None
    if args.retrain:
        train_res = train_and_evaluate(features_df, settings)
        train_out = {
            "active_models": train_res["active_models"],
            "parity_max_abs_diff": (train_res["export_result"] or {}).get(
                "parity_max_abs_diff"
            ),
        }
    status = update_pipeline_status(
        settings, last_step="daily", sources=sources, extra_warnings=warnings
    )
    print(
        json.dumps(
            {
                "snapshot_as_of": snap["as_of_date"],
                "snapshot_rows": len(snap["rows"]),
                "stock_files_exported": stock_files,
                "retrained": train_out,
                "status": status,
            },
            indent=2,
        )
    )
    return 0


def cmd_train(settings: Settings, args: argparse.Namespace) -> int:
    if not settings.features_parquet.exists():
        raise RuntimeError(
            f"Missing {settings.features_parquet}. Run `build-features` first."
        )
    features_df = pd.read_parquet(settings.features_parquet)
    result = train_and_evaluate(
        features_df,
        settings,
        n_splits=args.folds,
        horizon=args.horizon,
        embargo_days=args.embargo,
        breakout_threshold=args.breakout_threshold,
        export_onnx=not args.no_export,
    )
    update_pipeline_status(settings, last_step="train")
    print(
        json.dumps(
            {
                "experiments_count": result["experiments_count"],
                "active_models": result["active_models"],
                "leaderboard_path": result["leaderboard_path"],
                "parity_max_abs_diff": (result["export_result"] or {}).get(
                    "parity_max_abs_diff"
                ),
            },
            indent=2,
        )
    )
    return 0


def cmd_export_onnx(settings: Settings, args: argparse.Namespace) -> int:
    res = export_saved_bundle(settings, opset=args.opset)
    update_pipeline_status(settings, last_step="export-onnx")
    print(
        json.dumps(
            {
                "manifest_path": str(settings.active_manifest_json),
                "models": [m["id"] for m in res["manifest"]["models"]],
                "parity_max_abs_diff": res["parity_max_abs_diff"],
            },
            indent=2,
        )
    )
    return 0
