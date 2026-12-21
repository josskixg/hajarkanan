"""CLI entry point `hajarkanan-ml` implementing the full dataset & ML pipeline."""

from __future__ import annotations

import argparse
import json
import logging
import sys

from hajarkanan_ml.cli_commands import (
    cmd_build_features,
    cmd_build_universe,
    cmd_export_snapshot,
    cmd_fetch,
    cmd_fetch_mtf,
    cmd_import_idx_csv,
    cmd_probe_sources,
)
from hajarkanan_ml.cli_pipeline import (
    cmd_daily,
    cmd_export_onnx,
    cmd_train,
)
from hajarkanan_ml.cli_sources import (
    add_source_commands,
    cmd_fetch_idx,
    cmd_fetch_ksei,
    cmd_fetch_news,
    cmd_fetch_tv,
)
from hajarkanan_ml.config import load_settings

logger = logging.getLogger("hajarkanan_ml")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="hajarkanan-ml", description="BEI/IDX ML & dataset pipeline"
    )
    p.add_argument("--data-dir", help="Override DATA_DIR root directory")
    p.add_argument(
        "-v", "--verbose", action="store_true", help="Enable verbose logging"
    )
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser(
        "probe-sources",
        help="Probe Yahoo Finance and IDX public API availability honestly",
    )
    sp_fetch = sub.add_parser(
        "fetch", help="Download historical EOD bars from Yahoo Finance v8"
    )
    sp_fetch.add_argument(
        "--symbols", help="Comma-separated IDX symbols (e.g. BBCA,BBRI,BMRI)"
    )
    sp_fetch.add_argument(
        "--symbols-file", help="Path to CSV file with IDX stock symbols"
    )
    sp_fetch.add_argument(
        "--starter",
        action="store_true",
        help="Use verified 20 liquid IDX blue-chip starter tickers",
    )
    sp_fetch.add_argument(
        "--years", type=int, help="Lookback years (default from ML_HISTORY_YEARS)"
    )
    sp_fetch.add_argument(
        "--delay", type=float, help="Delay seconds between Yahoo requests"
    )

    sp_imp = sub.add_parser(
        "import-idx-csv", help="Import user-exported IDX Stock Summary CSV/JSON files"
    )
    sp_imp.add_argument(
        "path", nargs="?", help="File or directory path (default ML_IDX_IMPORT_DIR)"
    )
    sp_imp.add_argument(
        "--date", help="Fallback YYYY-MM-DD date if file lacks Date column"
    )
    sp_imp.add_argument(
        "--include-non-equity",
        action="store_true",
        help="Do not filter warrants/rights/ETFs",
    )

    sub.add_parser("build-universe", help="Compute point-in-time liquid IDX universe")
    sp_feat = sub.add_parser(
        "build-features", help="Compute features and export JSON snapshots"
    )
    sp_feat.add_argument("--snapshot-days", type=int, default=None)
    sp_feat.add_argument("--stock-bars", type=int, default=500)

    sp_snap = sub.add_parser(
        "export-snapshot",
        help="Re-export feature_snapshot.json and stock JSONs from Parquet",
    )
    sp_snap.add_argument("--snapshot-days", type=int, default=None)
    sp_snap.add_argument("--stock-bars", type=int, default=500)

    sp_train = sub.add_parser(
        "train",
        help="Train multi-target models with purged walk-forward CV + BEI backtest",
    )
    sp_train.add_argument("--folds", type=int, default=4)
    sp_train.add_argument("--horizon", type=int, default=5)
    sp_train.add_argument("--embargo", type=int, default=2)
    sp_train.add_argument("--breakout-threshold", type=float, default=0.05)
    sp_train.add_argument("--no-export", action="store_true")

    sp_exp = sub.add_parser(
        "export-onnx",
        help="Export trained model bundle to ONNX + golden parity JSON + manifest",
    )
    sp_exp.add_argument("--opset", type=int, default=None)

    sp_mtf = sub.add_parser(
        "fetch-mtf",
        help="Fetch intraday bars (TradingView primary, Yahoo fallback) and resample 4h/1w/1mo",
    )
    sp_mtf.add_argument("--symbols", help="Comma-separated IDX symbols")
    sp_mtf.add_argument(
        "--symbols-file", help="Path to CSV file with IDX stock symbols"
    )
    sp_mtf.add_argument("--starter", action="store_true")
    sp_mtf.add_argument(
        "--timeframes", default="1h,15m,5m,30m,1m", help="Comma-separated intraday TFs"
    )
    sp_mtf.add_argument("--workers", type=int, default=6)

    add_source_commands(sub)

    sp_daily = sub.add_parser(
        "daily",
        help="Run daily refresh: fetch, import CSVs, universe, features, snapshot",
    )
    sp_daily.add_argument("--symbols", help="Optional comma-separated IDX symbols")
    sp_daily.add_argument("--symbols-file", help="Optional symbols CSV path")
    sp_daily.add_argument("--years", type=int, help="Lookback years")
    sp_daily.add_argument("--delay", type=float, help="Yahoo request delay seconds")
    sp_daily.add_argument("--skip-fetch", action="store_true")
    sp_daily.add_argument("--retrain", action="store_true")
    sp_daily.add_argument("--snapshot-days", type=int, default=None)
    sp_daily.add_argument("--stock-bars", type=int, default=500)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    settings = load_settings(args.data_dir)
    dispatch = {
        "probe-sources": cmd_probe_sources,
        "fetch": cmd_fetch,
        "fetch-mtf": cmd_fetch_mtf,
        "fetch-idx": cmd_fetch_idx,
        "fetch-tv": cmd_fetch_tv,
        "fetch-ksei": cmd_fetch_ksei,
        "fetch-news": cmd_fetch_news,
        "import-idx-csv": cmd_import_idx_csv,
        "build-universe": cmd_build_universe,
        "build-features": cmd_build_features,
        "export-snapshot": cmd_export_snapshot,
        "train": cmd_train,
        "export-onnx": cmd_export_onnx,
        "daily": cmd_daily,
    }
    try:
        return int(dispatch[args.command](settings, args))
    except Exception as exc:
        logger.error("%s", exc, exc_info=args.verbose)
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
