"""TradingView Indonesia scanner enrichment for the liquid universe (optional URnetwork proxy)."""

from __future__ import annotations

import logging
from typing import Any

import pandas as pd
from curl_cffi import requests as curl_requests

from hajarkanan_ml.config import Settings
from hajarkanan_ml.sources.urnetwork import list_proxy_urls, resolve_api_key
from hajarkanan_ml.storage import utc_now_iso, write_json_atomic

logger = logging.getLogger("hajarkanan_ml")

TV_SCAN_URL = "https://scanner.tradingview.com/indonesia/scan"
TV_IMPERSONATE = "chrome136"

TV_FIELDS = [
    "name",
    "description",
    "sector",
    "industry",
    "exchange",
    "close",
    "change",
    "volume",
    "value_traded",
    "market_cap_basic",
    "total_shares_outstanding_fundamental",
    "float_shares_outstanding",
    "price_earnings_ttm",
    "price_book_fq",
    "price_sales_current",
    "enterprise_value_ebitda_ttm",
    "return_on_equity",
    "return_on_assets",
    "debt_to_equity",
    "current_ratio",
    "gross_margin",
    "operating_margin",
    "net_margin",
    "total_revenue",
    "net_income_fy",
    "dividend_yield_recent",
    "beta_1_year",
    "average_volume_10d_calc",
    "average_volume_30d_calc",
    "average_volume_90d_calc",
    "relative_volume_10d_calc",
    "volatility_d",
    "volatility_w",
    "volatility_m",
    "rsi",
    "rsi7",
    "macd_macd",
    "macd_signal",
    "adx",
    "atr",
    "perf_w",
    "perf_1m",
    "perf_3m",
    "perf_6m",
    "perf_ytd",
    "perf_y",
    "price_52_week_high",
    "price_52_week_low",
    "recommend_all",
]
BASE_COLUMNS = ["tv_ticker", "symbol", "fetched_at"] + TV_FIELDS
DIVIDEND_FALLBACKS = ["dividends_yield_current", "dividends_yield"]
# Scanner field names verified against scanner.tradingview.com/indonesia/scan.
TV_FIELD_MAP = {
    "value_traded": "Value.Traded",
    "volatility_d": "Volatility.D",
    "volatility_w": "Volatility.W",
    "volatility_m": "Volatility.M",
    "rsi": "RSI",
    "rsi7": "RSI7",
    "macd_macd": "MACD.macd",
    "macd_signal": "MACD.signal",
    "adx": "ADX",
    "atr": "ATR",
    "perf_w": "Perf.W",
    "perf_1m": "Perf.1M",
    "perf_3m": "Perf.3M",
    "perf_6m": "Perf.6M",
    "perf_ytd": "Perf.YTD",
    "perf_y": "Perf.Y",
    "recommend_all": "Recommend.All",
}
QUERY_COLUMNS = list(
    dict.fromkeys(
        [TV_FIELD_MAP.get(f, f) for f in TV_FIELDS if f != "dividend_yield_recent"]
        + DIVIDEND_FALLBACKS
    )
)


def _new_tv_session(proxy_url: str | None = None) -> Any:
    kwargs: dict[str, Any] = {"impersonate": TV_IMPERSONATE}
    if proxy_url:
        kwargs["proxies"] = {"http": proxy_url, "https": proxy_url}
    return curl_requests.Session(**kwargs)


def _scan_chunk(
    tickers: list[str],
    *,
    proxy_urls: list[str],
    sessions: dict[str | None, Any],
    timeout: float,
    start_index: int,
) -> tuple[list[dict[str, Any]], int]:
    candidates: list[str | None] = list(proxy_urls) + [None]
    payload = {
        "symbols": {"tickers": tickers, "query": {"types": []}},
        "columns": QUERY_COLUMNS,
    }
    last_error: Exception | None = None
    for offset in range(len(candidates)):
        idx = (start_index + offset) % len(candidates)
        proxy = candidates[idx]
        try:
            if proxy not in sessions:
                sessions[proxy] = _new_tv_session(proxy)
            resp = sessions[proxy].post(TV_SCAN_URL, json=payload, timeout=timeout)
            content_type = str(resp.headers.get("content-type", "")).lower()
            if resp.status_code != 200 or "json" not in content_type:
                raise RuntimeError(
                    f"TradingView HTTP {resp.status_code} content-type={content_type[:40]}"
                )
            return list(resp.json().get("data") or []), idx
        except Exception as exc:
            last_error = exc
    raise RuntimeError(
        f"TradingView scan failed for {len(tickers)} tickers: {last_error}"
    )


def build_fundamentals_frame(
    symbols: list[str],
    rows_by_ticker: dict[str, dict[str, Any]],
    *,
    fetched_at: str,
    previous: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Map scanner rows to the canonical 52-column fundamentals schema."""
    records: list[dict[str, Any]] = []
    for raw_sym in symbols:
        sym = str(raw_sym).strip().upper().removesuffix(".JK")
        ticker = f"IDX:{sym}"
        values = rows_by_ticker.get(ticker)
        if values is None:
            if previous is not None and not previous.empty:
                old = previous[previous["symbol"] == sym]
                if not old.empty:
                    rec = old.iloc[0].to_dict()
                    rec["fetched_at"] = fetched_at
                    records.append(rec)
            continue
        rec: dict[str, Any] = {
            "tv_ticker": ticker,
            "symbol": sym,
            "fetched_at": fetched_at,
        }
        for field in TV_FIELDS:
            if field == "dividend_yield_recent":
                value = None
                for alt in DIVIDEND_FALLBACKS:
                    if values.get(alt) is not None:
                        value = values[alt]
                        break
                rec[field] = value
            else:
                rec[field] = values.get(TV_FIELD_MAP.get(field, field))
        records.append(rec)
    if not records:
        return pd.DataFrame(columns=BASE_COLUMNS)
    return pd.DataFrame(records).reindex(columns=BASE_COLUMNS)


def enrich_fundamentals(
    settings: Settings,
    symbols: list[str],
    *,
    use_proxy: bool = True,
    api_key: str | None = None,
    chunk_size: int = 100,
    timeout: float = 30.0,
) -> dict[str, Any]:
    """Refresh TradingView fundamentals for symbols and update Parquet/DuckDB/JSON."""
    settings.ensure_dirs()
    clean_symbols = [
        str(s).strip().upper().removesuffix(".JK") for s in symbols if str(s).strip()
    ]
    if not clean_symbols:
        raise ValueError("No symbols supplied for TradingView enrichment")
    fetched_at = utc_now_iso()

    proxy_urls: list[str] = []
    proxy_error: str | None = None
    if use_proxy and resolve_api_key(api_key):
        try:
            proxy_urls = list_proxy_urls(api_key)
        except Exception as exc:
            proxy_error = f"{type(exc).__name__}: {exc}"

    chunks = [
        clean_symbols[i : i + chunk_size]
        for i in range(0, len(clean_symbols), chunk_size)
    ]
    sessions: dict[str | None, Any] = {}
    rows: list[dict[str, Any]] = []
    proxy_used = False
    try:
        for chunk_idx, chunk in enumerate(chunks):
            tickers = [f"IDX:{sym}" for sym in chunk]
            data, chosen_idx = _scan_chunk(
                tickers,
                proxy_urls=proxy_urls,
                sessions=sessions,
                timeout=timeout,
                start_index=chunk_idx,
            )
            if proxy_urls and chosen_idx < len(proxy_urls):
                proxy_used = True
            for row in data:
                entry: dict[str, Any] = {"s": row.get("s")}
                entry.update(dict(zip(QUERY_COLUMNS, row.get("d") or [])))
                rows.append(entry)
    finally:
        for session in sessions.values():
            session.close()

    rows_by_ticker = {str(r["s"]): r for r in rows if r.get("s")}
    parquet_path = settings.curated_dir / "fundamentals_tv.parquet"
    previous = pd.read_parquet(parquet_path) if parquet_path.exists() else None
    df = build_fundamentals_frame(
        clean_symbols, rows_by_ticker, fetched_at=fetched_at, previous=previous
    )
    df.to_parquet(parquet_path, index=False, compression="zstd")

    export_path = settings.export_dir / "fundamentals_tv.json"
    write_json_atomic(
        export_path,
        {
            "fetched_at": fetched_at,
            "source": "tradingview_indonesia_scanner",
            "count": int(len(df)),
            "items": df.to_dict(orient="records"),
        },
    )

    dividend_nonnull = int(df["dividend_yield_recent"].notna().sum()) if len(df) else 0
    return {
        "symbols_requested": len(clean_symbols),
        "rows_written": int(len(df)),
        "rows_updated": int(sum(1 for r in rows if r.get("s"))),
        "dividend_yield_nonnull_pct": round(dividend_nonnull / len(df) * 100.0, 2)
        if len(df)
        else 0.0,
        "proxies_listed": len(proxy_urls),
        "proxy_used": proxy_used,
        "proxy_error": proxy_error,
        "output_parquet": str(parquet_path),
        "export_json": str(export_path),
    }
