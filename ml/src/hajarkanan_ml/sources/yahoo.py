"""Yahoo Finance v8 chart API downloader for IDX (.JK) equities."""

from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests

from hajarkanan_ml.idx_rules import is_regular_equity_symbol, normalize_symbol
from hajarkanan_ml.storage import BAR_COLUMNS, normalize_bars_df, utc_now_iso

logger = logging.getLogger(__name__)

JAKARTA_TZ = ZoneInfo("Asia/Jakarta")
YAHOO_CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)


def to_yahoo_ticker(symbol: str) -> str:
    code = normalize_symbol(symbol)
    return f"{code}.JK"


def _make_session() -> requests.Session:
    session = requests.Session()
    session.headers.update({"User-Agent": DEFAULT_USER_AGENT, "Accept": "application/json"})
    return session


def probe_yahoo(symbol: str = "BBCA", timeout: float = 10.0) -> dict[str, Any]:
    """Check Yahoo Finance v8 chart endpoint reachability honestly."""
    checked = utc_now_iso()
    url = YAHOO_CHART_URL.format(ticker=to_yahoo_ticker(symbol))
    try:
        resp = _make_session().get(url, params={"range": "5d", "interval": "1d"}, timeout=timeout)
        if resp.status_code == 200:
            payload = resp.json()
            res = payload.get("chart", {}).get("result")
            if res:
                return {
                    "name": "yahoo_finance",
                    "status": "ok",
                    "last_checked": checked,
                    "detail": f"200 OK ({to_yahoo_ticker(symbol)} chart API reachable; value_idr estimated as close*volume)",
                }
            return {
                "name": "yahoo_finance",
                "status": "error",
                "last_checked": checked,
                "detail": "200 OK but empty chart result",
            }
        return {
            "name": "yahoo_finance",
            "status": "blocked" if resp.status_code in (401, 403, 429) else "error",
            "last_checked": checked,
            "detail": f"HTTP {resp.status_code}",
        }
    except Exception as exc:
        return {
            "name": "yahoo_finance",
            "status": "error",
            "last_checked": checked,
            "detail": f"{type(exc).__name__}: {exc}",
        }


def parse_yahoo_chart_payload(symbol: str, payload: dict[str, Any]) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Parse Yahoo v8 chart JSON into canonical EOD bar rows using Asia/Jakarta dates."""
    code = normalize_symbol(symbol)
    chart = payload.get("chart", {})
    err = chart.get("error")
    if err:
        raise ValueError(f"Yahoo chart error for {code}: {err}")
    results = chart.get("result") or []
    if not results:
        return pd.DataFrame(columns=BAR_COLUMNS), {}

    res = results[0]
    meta = res.get("meta") or {}
    timestamps = res.get("timestamp") or []
    indicators = res.get("indicators") or {}
    quote_list = indicators.get("quote") or [{}]
    quote = quote_list[0] if quote_list else {}
    adj_list = indicators.get("adjclose") or [{}]
    adj_close = (adj_list[0] if adj_list else {}).get("adjclose") or [None] * len(timestamps)

    if not timestamps:
        return pd.DataFrame(columns=BAR_COLUMNS), meta

    opens = quote.get("open") or [None] * len(timestamps)
    highs = quote.get("high") or [None] * len(timestamps)
    lows = quote.get("low") or [None] * len(timestamps)
    closes = quote.get("close") or [None] * len(timestamps)
    volumes = quote.get("volume") or [None] * len(timestamps)

    rows = []
    for i, ts in enumerate(timestamps):
        c = closes[i] if i < len(closes) else None
        if c is None or not np.isfinite(float(c)) or float(c) <= 0:
            continue
        dt_wib = datetime.fromtimestamp(int(ts), tz=timezone.utc).astimezone(JAKARTA_TZ)
        o = opens[i] if i < len(opens) else c
        h = highs[i] if i < len(highs) else c
        lo = lows[i] if i < len(lows) else c
        v = volumes[i] if i < len(volumes) else 0
        ac = adj_close[i] if i < len(adj_close) else c

        close_f = float(c)
        open_f = float(o) if o is not None and np.isfinite(float(o)) else close_f
        high_f = float(h) if h is not None and np.isfinite(float(h)) else close_f
        low_f = float(lo) if lo is not None and np.isfinite(float(lo)) else close_f
        vol_f = float(v) if v is not None and np.isfinite(float(v)) else 0.0
        adj_f = float(ac) if ac is not None and np.isfinite(float(ac)) and float(ac) > 0 else close_f

        # Yahoo does not provide official IDX IDR value, frequency, or foreign flow.
        # Estimate value_idr = close * volume and tag value_source clearly.
        val_est = close_f * vol_f if vol_f >= 0 else np.nan

        rows.append(
            {
                "symbol": code,
                "date": dt_wib.strftime("%Y-%m-%d"),
                "open": open_f,
                "high": high_f,
                "low": low_f,
                "close": close_f,
                "adj_close": adj_f,
                "volume": vol_f,
                "value_idr": val_est,
                "frequency": np.nan,
                "foreign_buy": np.nan,
                "foreign_sell": np.nan,
                "foreign_net": np.nan,
                "foreign_available": False,
                "frequency_available": False,
                "value_source": "yahoo_estimate_close_x_volume",
                "data_source": "yahoo_finance",
                "is_suspended": vol_f <= 0,
            }
        )

    return normalize_bars_df(pd.DataFrame(rows)), meta


def fetch_symbol_history(
    symbol: str,
    *,
    years: int = 6,
    session: requests.Session | None = None,
    timeout: float = 20.0,
    max_retries: int = 3,
    backoff_sec: float = 1.5,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Fetch daily historical EOD bars for one IDX symbol from Yahoo Finance v8."""
    code = normalize_symbol(symbol)
    url = YAHOO_CHART_URL.format(ticker=to_yahoo_ticker(code))
    now_utc = datetime.now(timezone.utc)
    period2 = int(now_utc.timestamp())
    period1 = int((now_utc - timedelta(days=int(years * 366))).timestamp())
    params = {
        "period1": period1,
        "period2": period2,
        "interval": "1d",
        "events": "div,splits",
        "includeAdjustedClose": "true",
    }

    sess = session or _make_session()
    last_exc: Exception | None = None
    for attempt in range(1, max_retries + 1):
        try:
            resp = sess.get(url, params=params, timeout=timeout)
            if resp.status_code == 200:
                df, meta = parse_yahoo_chart_payload(code, resp.json())
                return df, meta
            if resp.status_code == 404:
                logger.warning("Yahoo 404 for %s.JK", code)
                return pd.DataFrame(columns=BAR_COLUMNS), {}
            if resp.status_code in (429, 500, 502, 503, 504):
                sleep_s = backoff_sec * (2 ** (attempt - 1))
                logger.warning("Yahoo HTTP %s for %s.JK (attempt %d/%d), retrying in %.1fs", resp.status_code, code, attempt, max_retries, sleep_s)
                time.sleep(sleep_s)
                continue
            raise RuntimeError(f"Yahoo HTTP {resp.status_code} for {code}.JK")
        except Exception as exc:
            last_exc = exc
            if attempt < max_retries:
                time.sleep(backoff_sec * (2 ** (attempt - 1)))
    if last_exc:
        raise last_exc
    raise RuntimeError(f"Failed fetching {code}.JK after {max_retries} retries")


def fetch_many_to_parquet(
    symbols: list[str],
    out_dir: Path,
    *,
    years: int = 6,
    delay_sec: float = 0.25,
    filter_equities: bool = True,
) -> dict[str, Any]:
    """Download Yahoo Finance EOD data for multiple symbols and save per-symbol Parquet."""
    out_dir.mkdir(parents=True, exist_ok=True)
    session = _make_session()
    summary: dict[str, Any] = {
        "requested": len(symbols),
        "fetched": 0,
        "skipped_non_equity": 0,
        "empty": 0,
        "failed": {},
        "total_rows": 0,
    }

    for idx, raw_sym in enumerate(symbols):
        code = normalize_symbol(raw_sym)
        if filter_equities and not is_regular_equity_symbol(code):
            summary["skipped_non_equity"] += 1
            continue
        try:
            df, meta = fetch_symbol_history(code, years=years, session=session)
            inst_type = meta.get("instrumentType")
            inst_name = meta.get("longName") or meta.get("shortName")
            if filter_equities and not is_regular_equity_symbol(code, instrument_name=inst_name, instrument_type=inst_type):
                summary["skipped_non_equity"] += 1
                logger.info("Skipping non-equity %s (type=%s, name=%s)", code, inst_type, inst_name)
                continue

            if df.empty:
                summary["empty"] += 1
                continue

            target = out_dir / f"{code}.parquet"
            # Merge incrementally with any existing raw parquet so older history is preserved.
            if target.exists():
                existing = pd.read_parquet(target)
                df = normalize_bars_df(pd.concat([existing, df], ignore_index=True))
            df.to_parquet(target, index=False, compression="zstd")
            summary["fetched"] += 1
            summary["total_rows"] += len(df)
        except Exception as exc:
            summary["failed"][code] = f"{type(exc).__name__}: {exc}"
            logger.warning("Failed %s: %s", code, exc)

        if delay_sec > 0 and idx < len(symbols) - 1:
            time.sleep(delay_sec)

    return summary
