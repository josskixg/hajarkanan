"""Backfill official IDX Stock Summary JSON into curated EOD bars."""

from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pandas as pd

from hajarkanan_ml.config import Settings
from hajarkanan_ml.sources.csv_import import parse_idx_summary_df
from hajarkanan_ml.sources.idx import (
    fetch_idx_summary_rows,
    new_idx_session,
)
from hajarkanan_ml.sources.urnetwork import list_proxy_urls, resolve_api_key
from hajarkanan_ml.storage import load_curated_bars, normalize_bars_df

logger = logging.getLogger("hajarkanan_ml")


def find_missing_idx_dates(
    bars: pd.DataFrame,
    symbols: list[str],
    *,
    start: str | None = None,
    end: str | None = None,
    force: bool = False,
) -> list[str]:
    """Return dates needing IDX data: row missing fields or missing for an active symbol."""
    if bars.empty:
        return []
    target = {s.strip().upper() for s in symbols if s and str(s).strip()}
    full = bars[bars["symbol"].isin(target)]
    if full.empty:
        return []
    df = full
    if start:
        df = df[df["date"] >= start]
    if end:
        df = df[df["date"] <= end]
    if df.empty:
        return []
    if force:
        return sorted(df["date"].dropna().unique().tolist())

    missing = df["foreign_buy"].isna() | df["frequency"].isna()
    gap_dates = set(df.loc[missing, "date"].dropna().unique().tolist())

    # Official IDX summary lists every listed stock each trading day, including
    # zero-volume/no-trade rows; an absent symbol-date inside its active span is a gap.
    candidate = bars["date"].dropna().astype(str).unique().tolist()
    if start:
        candidate = [d for d in candidate if d >= start]
    if end:
        candidate = [d for d in candidate if d <= end]
    bounds = full.groupby("symbol")["date"].agg(["min", "max"])
    present = set(zip(df["symbol"], df["date"]))
    for sym, row in bounds.iterrows():
        lo, hi = str(row["min"]), str(row["max"])
        for day in candidate:
            if lo <= day <= hi and (sym, day) not in present:
                gap_dates.add(day)
    return sorted(gap_dates)


def _probe_proxy(proxy_url: str, probe_day: str, timeout: float) -> str | None:
    session = new_idx_session(proxy_url=proxy_url)
    try:
        fetch_idx_summary_rows(probe_day, session, timeout=timeout)
        return proxy_url
    except Exception:
        return None
    finally:
        session.close()


def _probe_proxies(proxy_urls: list[str], probe_day: str, timeout: float) -> list[str]:
    if not proxy_urls:
        return []
    with ThreadPoolExecutor(max_workers=min(10, len(proxy_urls))) as pool:
        results = pool.map(lambda u: _probe_proxy(u, probe_day, timeout), proxy_urls)
        return [url for url in results if url]


def _fetch_chunk(
    dates: list[str],
    symbols: set[str],
    proxy_urls: list[str],
    *,
    chunk_index: int,
    timeout: float,
    delay: float,
) -> dict[str, Any]:
    proxy_sessions = [new_idx_session(proxy_url=url) for url in proxy_urls]
    direct_session = new_idx_session()
    proxy_pos = chunk_index % len(proxy_sessions) if proxy_sessions else 0
    frames: list[pd.DataFrame] = []
    ok_dates = 0
    empty_dates: list[str] = []
    failed: list[dict[str, str]] = []
    proxy_hits = 0
    direct_hits = 0
    try:
        for day in dates:
            rows: list[dict[str, Any]] | None = None
            last_error = "unknown error"
            total_attempts = len(proxy_sessions) + 2
            for attempt in range(total_attempts):
                use_direct = attempt >= len(proxy_sessions)
                if use_direct:
                    session = direct_session
                else:
                    idx = (proxy_pos + attempt) % len(proxy_sessions)
                    session = proxy_sessions[idx]
                try:
                    rows = fetch_idx_summary_rows(day, session, timeout=timeout)
                    if use_direct:
                        direct_hits += 1
                    else:
                        proxy_pos = idx
                        proxy_hits += 1
                    break
                except Exception as exc:
                    last_error = f"{type(exc).__name__}: {exc}"
                    time.sleep(max(0.2, delay))
            if rows is None:
                failed.append({"date": day, "error": last_error})
            elif not rows:
                empty_dates.append(day)
            else:
                parsed = parse_idx_summary_df(
                    pd.DataFrame(rows),
                    source_name=day,
                    default_date=day,
                    filter_equities=True,
                )
                parsed = parsed[parsed["symbol"].isin(symbols)]
                if parsed.empty:
                    empty_dates.append(day)
                else:
                    frames.append(parsed)
                    ok_dates += 1
            if delay > 0:
                time.sleep(delay)
    finally:
        for session in proxy_sessions:
            session.close()
        direct_session.close()
    return {
        "frames": frames,
        "ok_dates": ok_dates,
        "empty_dates": empty_dates,
        "failed": failed,
        "proxy_hits": proxy_hits,
        "direct_hits": direct_hits,
    }


def backfill_idx_summary(
    settings: Settings,
    symbols: list[str],
    *,
    start: str | None = None,
    end: str | None = None,
    force: bool = False,
    workers: int = 4,
    delay: float = 0.05,
    timeout: float = 30.0,
    use_proxy: bool = True,
    api_key: str | None = None,
) -> dict[str, Any]:
    """Fetch missing IDX summary days and merge them into the raw IDX parquet."""
    settings.ensure_dirs()
    target = sorted(
        {s.strip().upper().removesuffix(".JK") for s in symbols if str(s).strip()}
    )
    if not target:
        raise ValueError("No symbols supplied for IDX backfill")
    bars = load_curated_bars(settings)
    dates = find_missing_idx_dates(bars, target, start=start, end=end, force=force)

    proxy_urls: list[str] = []
    proxy_error: str | None = None
    if use_proxy and resolve_api_key(api_key):
        try:
            proxy_urls = list_proxy_urls(api_key)
        except Exception as exc:
            proxy_error = f"{type(exc).__name__}: {exc}"

    working_proxies: list[str] = []
    if proxy_urls and dates:
        working_proxies = _probe_proxies(proxy_urls, dates[0], min(timeout, 15.0))
        logger.info(
            "URnetwork proxies: %d listed, %d passed IDX probe",
            len(proxy_urls),
            len(working_proxies),
        )

    if not dates:
        return {
            "symbols": len(target),
            "dates_requested": 0,
            "dates_fetched": 0,
            "dates_empty": 0,
            "dates_failed": 0,
            "rows_fetched": 0,
            "rows_total_after_merge": int(
                len(pd.read_parquet(_merged_path(settings)))
                if _merged_path(settings).exists()
                else 0
            ),
            "proxies_listed": len(proxy_urls),
            "proxies_passed": len(working_proxies),
            "proxy_error": proxy_error,
        }

    n_workers = max(1, min(int(workers), len(dates)))
    chunks = [dates[i::n_workers] for i in range(n_workers)]
    results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=n_workers) as pool:
        futures = [
            pool.submit(
                _fetch_chunk,
                chunk,
                set(target),
                working_proxies,
                chunk_index=i,
                timeout=timeout,
                delay=delay,
            )
            for i, chunk in enumerate(chunks)
        ]
        for i, fut in enumerate(futures, start=1):
            res = fut.result()
            results.append(res)
            logger.info(
                "IDX backfill worker %d/%d done: %d dates fetched, %d failed",
                i,
                n_workers,
                res["ok_dates"],
                len(res["failed"]),
            )

    frames = [frame for res in results for frame in res["frames"]]
    empty_dates = [day for res in results for day in res["empty_dates"]]
    failed = [item for res in results for item in res["failed"]]
    proxy_hits = sum(res["proxy_hits"] for res in results)
    direct_hits = sum(res["direct_hits"] for res in results)

    merged_path = _merged_path(settings)
    rows_before = 0
    if frames:
        new_df = normalize_bars_df(pd.concat(frames, ignore_index=True))
        if merged_path.exists():
            prev = pd.read_parquet(merged_path)
            rows_before = len(prev)
            combined = normalize_bars_df(pd.concat([prev, new_df], ignore_index=True))
        else:
            combined = new_df
        merged_path.parent.mkdir(parents=True, exist_ok=True)
        combined.to_parquet(merged_path, index=False, compression="zstd")
    else:
        combined = (
            pd.read_parquet(merged_path) if merged_path.exists() else pd.DataFrame()
        )
        rows_before = len(combined)

    return {
        "symbols": len(target),
        "date_range": [dates[0], dates[-1]],
        "dates_requested": len(dates),
        "dates_fetched": sum(res["ok_dates"] for res in results),
        "dates_empty": len(empty_dates),
        "empty_dates_sample": empty_dates[:10],
        "dates_failed": len(failed),
        "failed_sample": failed[:10],
        "rows_fetched": int(len(new_df)) if frames else 0,
        "rows_before": int(rows_before),
        "rows_total_after_merge": int(len(combined)),
        "proxy_hits": proxy_hits,
        "direct_hits": direct_hits,
        "proxies_listed": len(proxy_urls),
        "proxies_passed": len(working_proxies),
        "proxy_error": proxy_error,
        "output_parquet": str(merged_path),
    }


def _merged_path(settings: Settings) -> Path:
    return settings.raw_idx_dir / "idx_summary_merged.parquet"
