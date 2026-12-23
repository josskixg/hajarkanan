"""Market news fetcher: live Kontan/CNBC RSS plus Google News historical search."""

from __future__ import annotations

import concurrent.futures as cf
import logging
import re
import time
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd
import requests

from hajarkanan_ml.config import Settings
from hajarkanan_ml.sources.news_parse import (
    NEWS_COLUMNS,
    _coerce_date,
    _date_bounds,
    google_windows,
    merge_news_frames,
    parse_rss_items,
    symbol_pattern,
)
from hajarkanan_ml.sources.news_parse import (
    clean_text as clean_text,
)
from hajarkanan_ml.sources.news_parse import (
    tag_symbols as tag_symbols,
)

logger = logging.getLogger(__name__)

LIVE_RSS_URLS = {
    "kontan": "https://investasi.kontan.co.id/rss",
    "cnbc_indonesia": "https://www.cnbcindonesia.com/market/rss",
}
GOOGLE_NEWS_URL = "https://news.google.com/rss/search"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)


def _new_session() -> requests.Session:
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    return session


def fetch_google_symbol(
    symbol: str,
    since: date,
    until: date,
    pattern: re.Pattern[str],
    *,
    timeout: float = 25.0,
    retries: int = 2,
) -> tuple[list[dict[str, str]], list[str]]:
    """Query Google News RSS in 3-month windows for one ticker."""
    session = _new_session()
    items: list[dict[str, str]] = []
    errors: list[str] = []
    try:
        for start, end in google_windows(since, until):
            query = f'"{symbol}" saham after:{start} before:{end}'
            params = {"q": query, "hl": "id", "gl": "ID", "ceid": "ID:id"}
            for attempt in range(retries + 1):
                try:
                    resp = session.get(GOOGLE_NEWS_URL, params=params, timeout=timeout)
                    if resp.status_code == 200:
                        items.extend(
                            parse_rss_items(
                                resp.content,
                                "google_news",
                                pattern,
                                extra_symbol=symbol,
                                force_extra=True,
                            )
                        )
                        break
                    if (
                        resp.status_code not in (429, 500, 502, 503, 504)
                        or attempt == retries
                    ):
                        errors.append(f"{start}..{end}: HTTP {resp.status_code}")
                        break
                except requests.RequestException as exc:
                    if attempt == retries:
                        errors.append(f"{start}..{end}: {type(exc).__name__}")
                        break
                time.sleep(1.0 * (attempt + 1))
    finally:
        session.close()
    return items, errors


def fetch_live_rss(
    pattern: re.Pattern[str], *, timeout: float = 20.0, retries: int = 1
) -> tuple[list[dict[str, str]], list[str]]:
    """Fetch current Kontan and CNBC Indonesia market RSS feeds."""
    session = _new_session()
    items: list[dict[str, str]] = []
    errors: list[str] = []
    try:
        for name, url in LIVE_RSS_URLS.items():
            for attempt in range(retries + 1):
                try:
                    resp = session.get(url, timeout=timeout)
                    if resp.status_code == 200:
                        items.extend(parse_rss_items(resp.content, name, pattern))
                        break
                    if attempt == retries:
                        errors.append(f"{name}: HTTP {resp.status_code}")
                        break
                except requests.RequestException as exc:
                    if attempt == retries:
                        errors.append(f"{name}: {type(exc).__name__}")
                        break
                time.sleep(1.0 * (attempt + 1))
    finally:
        session.close()
    return items, errors


def _write_view(duckdb_path: Path, parquet_path: Path, view: str) -> None:
    escaped = str(parquet_path).replace("\\", "/").replace("'", "''")
    con = duckdb.connect(str(duckdb_path))
    try:
        con.execute(
            f"CREATE OR REPLACE VIEW {view} AS SELECT * FROM read_parquet('{escaped}')"
        )
    finally:
        con.close()


def fetch_market_news(
    settings: Settings,
    symbols: list[str],
    *,
    since: str | date = "2025-01-01",
    until: str | date | None = None,
    workers: int = 6,
    include_live: bool = True,
    include_google: bool = True,
    timeout: float = 25.0,
    retries: int = 2,
) -> dict[str, Any]:
    """Fetch live RSS and historical Google News, merge into Parquet + DuckDB view."""
    settings.ensure_dirs()
    start_date = _coerce_date(since)
    end_date = _coerce_date(until)
    target = sorted(
        {
            s.strip().upper().removesuffix(".JK")
            for s in (symbols or [])
            if str(s).strip()
        }
    )
    if not target:
        raise ValueError("No symbols supplied for news fetch")
    pattern = symbol_pattern(target)

    incoming: list[dict[str, str]] = []
    live_failures: list[str] = []
    live_count = 0
    if include_live:
        live_items, live_failures = fetch_live_rss(
            pattern, timeout=min(timeout, 20.0), retries=min(retries, 1)
        )
        live_count = len(live_items)
        incoming.extend(live_items)

    google_count = 0
    google_failures: list[str] = []
    if include_google:
        with cf.ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            futures = {
                pool.submit(
                    fetch_google_symbol,
                    sym,
                    start_date,
                    end_date,
                    pattern,
                    timeout=timeout,
                    retries=retries,
                ): sym
                for sym in target
            }
            for done, fut in enumerate(cf.as_completed(futures), start=1):
                sym = futures[fut]
                try:
                    items, errors = fut.result()
                except Exception as exc:
                    items, errors = [], [f"worker: {type(exc).__name__}: {exc}"]
                google_count += len(items)
                incoming.extend(items)
                google_failures.extend(f"{sym} {err}" for err in errors)
                if done % 25 == 0 or done == len(target):
                    logger.info(
                        "Google News fetched %d/%d symbols (%d items so far)",
                        done,
                        len(target),
                        google_count,
                    )

    out_path = settings.curated_dir / "market_news_rss.parquet"
    existing = (
        pd.read_parquet(out_path)
        if out_path.exists()
        else pd.DataFrame(columns=NEWS_COLUMNS)
    )
    old_links = set(existing["link"].astype(str)) if not existing.empty else set()
    merged = merge_news_frames(existing, incoming)
    tmp = out_path.with_suffix(".parquet.tmp")
    merged.to_parquet(tmp, index=False, compression="zstd")
    tmp.replace(out_path)
    _write_view(settings.duckdb_path, out_path, "market_news_rss")

    all_tags = {
        s.strip()
        for v in merged["mentioned_symbols"]
        for s in str(v).split(",")
        if s.strip()
    }
    date_min, date_max = _date_bounds(merged)
    new_rows = len(set(merged["link"].astype(str)) - old_links)
    return {
        "since": start_date.isoformat(),
        "until": end_date.isoformat(),
        "symbols_requested": len(target),
        "live_items": live_count,
        "google_items": google_count,
        "live_failures": live_failures,
        "google_failures": len(google_failures),
        "google_failure_sample": google_failures[:10],
        "rows_before": len(existing),
        "rows_total": len(merged),
        "new_links": int(new_rows),
        "mentioned_symbols": len(all_tags),
        "sources": {str(k): int(v) for k, v in merged["source"].value_counts().items()},
        "date_min": date_min,
        "date_max": date_max,
        "output_parquet": str(out_path),
        "view": "market_news_rss",
    }
