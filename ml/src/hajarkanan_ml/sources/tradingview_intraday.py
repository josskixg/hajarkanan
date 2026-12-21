"""TradingView public chart websocket client for IDX intraday bars.

Requests the maximum bar count the public websocket accepts; the server caps
results at the plan/timeframe retention limit (``data_completed: limit``).
Used to repair Yahoo intraday gaps and extend history beyond Yahoo windows.
"""

from __future__ import annotations

import concurrent.futures as cf
import json
import math
import random
import string
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import pandas as pd
import websocket

from hajarkanan_ml.idx_rules import normalize_symbol

WIB = timezone(timedelta(hours=7))
TV_WS_URL = "wss://data.tradingview.com/socket.io/websocket?from=chart%2F&type=chart"
TV_ORIGIN = "https://data.tradingview.com"
# Server enforces the real cap (anonymous: 1m ~1 month .. 1h ~4 years).
TV_MAX_BARS = 100000
TV_RESOLUTIONS: dict[str, str] = {
    "1m": "1",
    "5m": "5",
    "15m": "15",
    "30m": "30",
    "1h": "60",
    # Daily is used only to refresh the split-adjustment reference, not by fetch-mtf.
    "1d": "1D",
}
TV_INTRADAY_COLS = [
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


def _ws_frame(message: dict[str, Any]) -> str:
    payload = json.dumps(message, separators=(",", ":"))
    return f"~m~{len(payload)}~m~{payload}"


def _new_session_id() -> str:
    suffix = "".join(random.choice(string.ascii_lowercase) for _ in range(12))
    return f"cs_{suffix}"


def _iter_payloads(raw: str) -> list[str]:
    parts = raw.split("~m~")
    if len(parts) < 3:
        return [raw] if raw else []
    payloads: list[str] = []
    i = 1
    while i + 1 < len(parts):
        payloads.append(parts[i + 1])
        i += 2
    return payloads


def parse_tv_intraday(
    symbol: str, bars_by_ts: dict[int, list[Any]], tf_label: str
) -> pd.DataFrame:
    """Convert raw TradingView ``[ts, o, h, l, c, v]`` bars into normalized WIB rows."""
    code = normalize_symbol(symbol)
    rows: list[dict[str, Any]] = []
    for ts in sorted(bars_by_ts):
        values = bars_by_ts[ts]
        if len(values) < 6:
            continue
        try:
            o, h, l, c = (float(values[i]) for i in range(1, 5))
            v = float(values[5]) if values[5] is not None else 0.0
        except (TypeError, ValueError):
            continue
        if not all(math.isfinite(x) for x in (o, h, l, c)) or c <= 0:
            continue
        if not math.isfinite(v) or v < 0:
            v = 0.0
        dt_wib = datetime.fromtimestamp(int(ts), tz=WIB)
        rows.append(
            {
                "symbol": code,
                "ts_utc": int(ts),
                "dt_wib": dt_wib.strftime("%Y-%m-%d %H:%M:%S"),
                "date": dt_wib.strftime("%Y-%m-%d"),
                "open": o,
                "high": h,
                "low": l,
                "close": c,
                "volume": v,
                "value_idr": c * v,
                "source": f"tradingview_{tf_label}",
            }
        )
    if not rows:
        return pd.DataFrame(columns=TV_INTRADAY_COLS)
    df = pd.DataFrame(rows, columns=TV_INTRADAY_COLS)
    return (
        df.drop_duplicates(subset=["symbol", "ts_utc"], keep="last")
        .sort_values(["symbol", "ts_utc"])
        .reset_index(drop=True)
    )


def fetch_tv_intraday_symbol(
    symbol: str,
    tf_label: str,
    *,
    n_bars: int = TV_MAX_BARS,
    timeout: float = 30.0,
) -> tuple[str, pd.DataFrame, str | None]:
    """Fetch one symbol/timeframe from TradingView; returns (code, bars, error)."""
    code = normalize_symbol(symbol)
    resolution = TV_RESOLUTIONS.get(tf_label)
    if resolution is None:
        raise ValueError(f"Unsupported TradingView timeframe: {tf_label}")

    empty = pd.DataFrame(columns=TV_INTRADAY_COLS)
    ws: Any = None
    try:
        ws = websocket.create_connection(
            TV_WS_URL,
            header=[f"Origin: {TV_ORIGIN}"],
            timeout=timeout,
        )
        session = _new_session_id()
        ws.send(_ws_frame({"m": "set_auth_token", "p": ["unauthorized_user_token"]}))
        ws.send(_ws_frame({"m": "chart_create_session", "p": [session, ""]}))
        tv_symbol = "=" + json.dumps({"adjustment": "splits", "symbol": f"IDX:{code}"})
        ws.send(
            _ws_frame({"m": "resolve_symbol", "p": [session, "sds_sym_1", tv_symbol]})
        )
        ws.send(
            _ws_frame(
                {
                    "m": "create_series",
                    "p": [
                        session,
                        "s1",
                        "s1",
                        "sds_sym_1",
                        resolution,
                        int(n_bars),
                        "",
                    ],
                }
            )
        )
        deadline = time.monotonic() + timeout
        bars: dict[int, list[Any]] = {}
        while time.monotonic() < deadline:
            raw = ws.recv()
            if not raw:
                continue
            for payload in _iter_payloads(str(raw)):
                if payload.startswith("~h~"):
                    ws.send(f"~m~{len(payload)}~m~{payload}")
                    continue
                try:
                    msg = json.loads(payload)
                except ValueError:
                    continue
                if not isinstance(msg, dict):
                    continue
                method = msg.get("m")
                params = msg.get("p") or []
                if method == "timescale_update":
                    data = (
                        params[1]
                        if len(params) > 1 and isinstance(params[1], dict)
                        else {}
                    )
                    for series in data.values():
                        if not isinstance(series, dict):
                            continue
                        for bar in series.get("s", []):
                            values = bar.get("v")
                            if values and len(values) >= 6 and values[0] is not None:
                                bars[int(values[0])] = values
                elif method == "series_completed":
                    df = parse_tv_intraday(code, bars, tf_label)
                    return code, df, None if not df.empty else "empty"
                elif method in ("symbol_error", "series_error"):
                    return code, empty, f"{method}: {str(params)[:100]}"
        if bars:
            df = parse_tv_intraday(code, bars, tf_label)
            return code, df, None if not df.empty else "empty"
        return code, empty, "timeout"
    except Exception as exc:
        return code, empty, f"{type(exc).__name__}: {exc}"[:120]
    finally:
        if ws is not None:
            try:
                ws.close()
            except Exception:
                pass


def _fetch_with_retry(
    code: str, tf_label: str, *, n_bars: int, timeout: float
) -> tuple[str, pd.DataFrame, str | None]:
    last_error = "unknown"
    for attempt in range(2):
        fetched_code, df_one, err = fetch_tv_intraday_symbol(
            code, tf_label, n_bars=n_bars, timeout=timeout
        )
        if err is None and not df_one.empty:
            return fetched_code, df_one, None
        last_error = err or "empty"
        if attempt == 0:
            time.sleep(0.5)
    return code, pd.DataFrame(columns=TV_INTRADAY_COLS), last_error


def fetch_tv_intraday_bars(
    symbols: list[str],
    tf_label: str,
    *,
    workers: int = 8,
    n_bars: int = TV_MAX_BARS,
    timeout: float = 30.0,
) -> tuple[pd.DataFrame, dict[str, str]]:
    """Fetch a batch of symbols for one timeframe; returns (combined df, failed map)."""
    if tf_label not in TV_RESOLUTIONS:
        raise ValueError(f"Unsupported TradingView timeframe: {tf_label}")
    clean_symbols = list(dict.fromkeys(normalize_symbol(s) for s in symbols))
    parts: list[pd.DataFrame] = []
    failed: dict[str, str] = {}
    with cf.ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        futs = [
            ex.submit(_fetch_with_retry, code, tf_label, n_bars=n_bars, timeout=timeout)
            for code in clean_symbols
        ]
        for fut in cf.as_completed(futs):
            code, df_one, err = fut.result()
            if err is not None or df_one.empty:
                failed[code] = err or "empty"
            else:
                parts.append(df_one)
    if not parts:
        return pd.DataFrame(columns=TV_INTRADAY_COLS), failed
    return pd.concat(parts, ignore_index=True), failed
