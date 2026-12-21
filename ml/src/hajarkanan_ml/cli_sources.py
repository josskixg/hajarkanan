"""CLI subcommands for IDX summary backfill and TradingView enrichment."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from hajarkanan_ml.config import Settings
from hajarkanan_ml.sources.idx import IDX_IMPERSONATE
from hajarkanan_ml.sources.idx_backfill import backfill_idx_summary
from hajarkanan_ml.sources.ksei import fetch_ksei_composition
from hajarkanan_ml.sources.news import fetch_market_news
from hajarkanan_ml.sources.symbols import load_symbols_from_csv
from hajarkanan_ml.sources.tradingview import enrich_fundamentals
from hajarkanan_ml.status import update_pipeline_status
from hajarkanan_ml.storage import (
    load_curated_bars,
    read_json_if_exists,
    rebuild_curated_bars,
    utc_now_iso,
)


def _resolve_symbols(settings: Settings, args: argparse.Namespace) -> list[str]:
    symbols_file = (
        Path(args.symbols_file)
        if getattr(args, "symbols_file", None)
        else settings.symbols_file
    )
    if symbols_file is None:
        default_file = settings.data_dir / "symbols_liquid_1b.csv"
        if default_file.exists():
            symbols_file = default_file
    if symbols_file is not None:
        return load_symbols_from_csv(symbols_file)
    inline = getattr(args, "symbols", None)
    if inline:
        return [s.strip().upper() for s in inline.split(",") if s.strip()]
    bars = load_curated_bars(settings)
    return sorted(bars["symbol"].dropna().unique().tolist()) if not bars.empty else []


def _idx_source_status(backfill: dict[str, Any]) -> dict[str, Any]:
    requested = int(backfill.get("dates_requested", 0))
    fetched = int(backfill.get("dates_fetched", 0))
    failed = int(backfill.get("dates_failed", 0))
    if requested == 0:
        detail = "no missing IDX Stock Summary dates in requested range"
    else:
        detail = (
            f"curl_cffi {IDX_IMPERSONATE} + optional URnetwork proxy; "
            f"{fetched}/{requested} dates, failed={failed}, "
            f"proxy_hits={backfill.get('proxy_hits', 0)}, "
            f"direct_hits={backfill.get('direct_hits', 0)}"
        )
    return {
        "name": "idx_stock_summary",
        "status": "ok" if failed == 0 else "error",
        "last_checked": utc_now_iso(),
        "detail": detail,
    }


def cmd_fetch_idx(settings: Settings, args: argparse.Namespace) -> int:
    symbols = _resolve_symbols(settings, args)
    if not symbols:
        raise RuntimeError("No symbols resolved. Pass --symbols-file or --symbols.")
    backfill = backfill_idx_summary(
        settings,
        symbols,
        start=args.start,
        end=args.end,
        force=args.force,
        workers=args.workers,
        delay=args.delay,
        use_proxy=not args.no_proxy,
    )
    merged = rebuild_curated_bars(settings)
    prev = read_json_if_exists(settings.pipeline_status_json) or {}
    sources = [
        s
        for s in prev.get("sources", [])
        if s.get("name") not in ("idx_public", "idx_stock_summary")
    ]
    sources.append(_idx_source_status(backfill))
    status = update_pipeline_status(settings, last_step="fetch-idx", sources=sources)
    print(
        json.dumps(
            {
                "backfill": backfill,
                "curated_rows": len(merged),
                "status": status,
            },
            indent=2,
        )
    )
    return 0 if backfill["dates_failed"] == 0 else 1


def cmd_fetch_tv(settings: Settings, args: argparse.Namespace) -> int:
    symbols = _resolve_symbols(settings, args)
    if not symbols:
        raise RuntimeError("No symbols resolved. Pass --symbols-file or --symbols.")
    summary = enrich_fundamentals(settings, symbols, use_proxy=not args.no_proxy)
    status = update_pipeline_status(settings, last_step="fetch-tv")
    print(json.dumps({"fundamentals": summary, "status": status}, indent=2))
    return 0


def cmd_fetch_ksei(settings: Settings, args: argparse.Namespace) -> int:
    symbols = [] if args.all_equities else _resolve_symbols(settings, args)
    summary = fetch_ksei_composition(settings, symbols, max_pages=args.pages)
    status = update_pipeline_status(settings, last_step="fetch-ksei")
    print(json.dumps({"ksei_composition": summary, "status": status}, indent=2))
    return 0 if not summary["failures"] else 1


def cmd_fetch_news(settings: Settings, args: argparse.Namespace) -> int:
    symbols = _resolve_symbols(settings, args)
    if not symbols:
        raise RuntimeError("No symbols resolved. Pass --symbols-file or --symbols.")
    summary = fetch_market_news(
        settings,
        symbols,
        since=args.since,
        until=args.until,
        workers=args.workers,
        include_live=not args.no_live,
        include_google=not args.no_google,
    )
    status = update_pipeline_status(settings, last_step="fetch-news")
    print(json.dumps({"news": summary, "status": status}, indent=2))
    return 0 if not summary["live_failures"] and summary["google_failures"] == 0 else 1


def add_source_commands(sub: argparse._SubParsersAction) -> None:
    sp_idx = sub.add_parser(
        "fetch-idx",
        help="Backfill official IDX Stock Summary JSON (foreign/frequency/value) via curl_cffi",
    )
    sp_idx.add_argument(
        "--symbols-file", help="CSV of IDX symbols (default symbols_liquid_1b.csv)"
    )
    sp_idx.add_argument("--symbols", help="Comma-separated IDX symbols")
    sp_idx.add_argument("--start", help="Start date YYYY-MM-DD (inclusive)")
    sp_idx.add_argument("--end", help="End date YYYY-MM-DD (inclusive)")
    sp_idx.add_argument(
        "--force", action="store_true", help="Refetch all trading dates in range"
    )
    sp_idx.add_argument("--workers", type=int, default=4)
    sp_idx.add_argument("--delay", type=float, default=0.05)
    sp_idx.add_argument(
        "--no-proxy", action="store_true", help="Do not use URnetwork proxy pool"
    )

    sp_tv = sub.add_parser(
        "fetch-tv",
        help="Refresh TradingView fundamentals (incl. dividend yield) via optional URnetwork proxy",
    )
    sp_tv.add_argument(
        "--symbols-file", help="CSV of IDX symbols (default symbols_liquid_1b.csv)"
    )
    sp_tv.add_argument("--symbols", help="Comma-separated IDX symbols")
    sp_tv.add_argument(
        "--no-proxy", action="store_true", help="Do not use URnetwork proxy pool"
    )

    sp_ksei = sub.add_parser(
        "fetch-ksei",
        help="Fetch KSEI Kepemilikan Efek monthly composition archives (history since Dec 2023)",
    )
    sp_ksei.add_argument(
        "--symbols-file", help="CSV of IDX symbols (default symbols_liquid_1b.csv)"
    )
    sp_ksei.add_argument("--symbols", help="Comma-separated IDX symbols")
    sp_ksei.add_argument(
        "--all-equities", action="store_true", help="Keep every EQUITY symbol"
    )
    sp_ksei.add_argument("--pages", type=int, default=5)

    sp_news = sub.add_parser(
        "fetch-news",
        help="Refresh live Kontan/CNBC RSS + Google News historical search into Parquet",
    )
    sp_news.add_argument(
        "--symbols-file", help="CSV of IDX symbols (default symbols_liquid_1b.csv)"
    )
    sp_news.add_argument("--symbols", help="Comma-separated IDX symbols")
    sp_news.add_argument("--since", default="2025-01-01")
    sp_news.add_argument("--until", default=None)
    sp_news.add_argument("--workers", type=int, default=6)
    sp_news.add_argument("--no-live", action="store_true")
    sp_news.add_argument("--no-google", action="store_true")
