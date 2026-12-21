"""Yahoo Finance v8 intraday bar parser and fallback fetcher."""

from __future__ import annotations

import math
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import pandas as pd
import requests

from hajarkanan_ml.idx_rules import normalize_symbol

WIB = timezone(timedelta(hours=7))

INTRADAY_COLS = [
    "symbol",
    "ts_utc",
    "dt_wib",
    "date",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "value_idr",
    "source",
]


def parse_yahoo_intraday(
    symbol: str, payload: dict[str, Any], tf_label: str
) -> pd.DataFrame:
    """Parse Yahoo Finance v8 intraday chart payload into normalized WIB bars."""
    code = normalize_symbol(symbol)
    chart = payload.get("chart") or {}
    results = chart.get("result") or []
    if not results:
        return pd.DataFrame(columns=INTRADAY_COLS)

    res = results[0]
    timestamps = res.get("timestamp") or []
    quotes = (res.get("indicators") or {}).get("quote") or []
    if not timestamps or not quotes:
        return pd.DataFrame(columns=INTRADAY_COLS)

    q = quotes[0]
    opens = q.get("open") or []
    highs = q.get("high") or []
    lows = q.get("low") or []
    closes = q.get("close") or []
    volumes = q.get("volume") or []

    rows: list[dict[str, Any]] = []
    for i, ts in enumerate(timestamps):
        if ts is None:
            continue
        o = opens[i] if i < len(opens) else None
        h = highs[i] if i < len(highs) else None
        l = lows[i] if i < len(lows) else None
        c = closes[i] if i < len(closes) else None
        v = volumes[i] if i < len(volumes) else None
        if None in (o, h, l, c):
            continue
        of, hf, lf, cf_ = float(o), float(h), float(l), float(c)
        vf = float(v) if v is not None else 0.0
        if not (
            math.isfinite(of)
            and math.isfinite(hf)
            and math.isfinite(lf)
            and math.isfinite(cf_)
            and cf_ > 0
        ):
            continue
        if not math.isfinite(vf) or vf < 0:
            vf = 0.0
        if vf <= 0:
            continue  # Yahoo emits spurious zero-volume bars inside gaps.
        dt_wib = datetime.fromtimestamp(int(ts), tz=WIB)
        rows.append(
            {
                "symbol": code,
                "ts_utc": int(ts),
                "dt_wib": dt_wib.strftime("%Y-%m-%d %H:%M:%S"),
                "date": dt_wib.strftime("%Y-%m-%d"),
                "open": of,
                "high": hf,
                "low": lf,
                "close": cf_,
                "volume": vf,
                "value_idr": cf_ * vf,
                "source": f"yahoo_{tf_label}",
            }
        )
    if not rows:
        return pd.DataFrame(columns=INTRADAY_COLS)
    df = pd.DataFrame(rows, columns=INTRADAY_COLS)
    return (
        df.drop_duplicates(subset=["symbol", "ts_utc"], keep="last")
        .sort_values(["symbol", "ts_utc"])
        .reset_index(drop=True)
    )


def fetch_yahoo_intraday_symbol(
    symbol: str, yahoo_interval: str, yahoo_range: str, tf_label: str
) -> tuple[str, pd.DataFrame, str | None]:
    """Fetch one symbol from Yahoo v8; returns (code, bars, error)."""
    code = normalize_symbol(symbol)
    ranges = [yahoo_range]
    if tf_label == "1h":
        ranges.extend(["2y", "1y", "6mo"])
    last_err = "retry_exhausted"
    for rng in ranges:
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{code}.JK?range={rng}&interval={yahoo_interval}"
        for attempt in range(3):
            try:
                r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
                if r.status_code == 429:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                if r.status_code == 422:
                    last_err = "http_422"
                    break
                if r.status_code != 200:
                    return (
                        code,
                        pd.DataFrame(columns=INTRADAY_COLS),
                        f"http_{r.status_code}",
                    )
                df = parse_yahoo_intraday(code, r.json(), tf_label)
                if df.empty:
                    return code, df, "empty"
                return code, df, None
            except Exception as exc:
                last_err = type(exc).__name__
                if attempt < 2:
                    time.sleep(0.5 * (attempt + 1))
    return code, pd.DataFrame(columns=INTRADAY_COLS), last_err
