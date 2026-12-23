"""Fetch real IDX market indices (IHSG/COMPOSITE, LQ45, IDX30) via TradingView WS."""

from __future__ import annotations

import contextlib
import json
import math
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import websocket

from hajarkanan_ml.sources.tradingview_intraday import (
    TV_MAX_BARS,
    TV_ORIGIN,
    TV_RESOLUTIONS,
    TV_WS_URL,
    _iter_payloads,
    _new_session_id,
    _ws_frame,
)

WIB = timezone(timedelta(hours=7))
INDEX_COLS = ["symbol", "ts_utc", "dt_wib", "date", "open", "high", "low", "close", "volume"]
INDEX_MAP: dict[str, str] = {
    "IHSG": "IDX:COMPOSITE",
    "LQ45": "IDX:LQ45",
    "IDX30": "IDX:IDX30",
}


def parse_tv_index_bars(symbol: str, bars_by_ts: dict[int, list[Any]]) -> pd.DataFrame:
    """Convert TradingView 5- or 6-element index bars into normalized WIB DataFrame."""
    rows: list[dict[str, Any]] = []
    for ts in sorted(bars_by_ts):
        vals = bars_by_ts[ts]
        if len(vals) < 5:
            continue
        try:
            o, h, lo, c = (float(vals[i]) for i in range(1, 5))
            v = float(vals[5]) if len(vals) >= 6 and vals[5] is not None else 0.0
        except (TypeError, ValueError):
            continue
        if not all(math.isfinite(x) for x in (o, h, lo, c)) or c <= 0:
            continue
        if not math.isfinite(v) or v < 0:
            v = 0.0
        dt_wib = datetime.fromtimestamp(int(ts), tz=WIB)
        rows.append(
            {
                "symbol": symbol,
                "ts_utc": int(ts),
                "dt_wib": dt_wib.strftime("%Y-%m-%d %H:%M:%S"),
                "date": dt_wib.strftime("%Y-%m-%d"),
                "open": o,
                "high": h,
                "low": lo,
                "close": c,
                "volume": v,
            }
        )
    if not rows:
        return pd.DataFrame(columns=INDEX_COLS)
    return (
        pd.DataFrame(rows, columns=INDEX_COLS)
        .drop_duplicates(subset=["symbol", "ts_utc"], keep="last")
        .sort_values("ts_utc")
        .reset_index(drop=True)
    )


def fetch_tv_index(
    alias: str,
    tf_label: str,
    *,
    n_bars: int = TV_MAX_BARS,
    timeout: float = 30.0,
) -> tuple[pd.DataFrame, str | None]:
    """Fetch one IDX index (`IHSG`, `LQ45`, or `IDX30`) from TradingView public WS."""
    tv_symbol = INDEX_MAP.get(alias.upper(), alias)
    resolution = TV_RESOLUTIONS.get(tf_label)
    if resolution is None:
        raise ValueError(f"Unsupported index timeframe: {tf_label}")

    ws: Any = None
    try:
        ws = websocket.create_connection(
            TV_WS_URL, header=[f"Origin: {TV_ORIGIN}"], timeout=timeout
        )
        sess = _new_session_id()
        ws.send(_ws_frame({"m": "set_auth_token", "p": ["unauthorized_user_token"]}))
        ws.send(_ws_frame({"m": "chart_create_session", "p": [sess, ""]}))
        ws.send(_ws_frame({"m": "resolve_symbol", "p": [sess, "sds_sym_1", tv_symbol]}))
        ws.send(
            _ws_frame(
                {
                    "m": "create_series",
                    "p": [sess, "s1", "s1", "sds_sym_1", resolution, int(n_bars), ""],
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
                    data = params[1] if len(params) > 1 and isinstance(params[1], dict) else {}
                    for series in data.values():
                        if not isinstance(series, dict):
                            continue
                        for bar in series.get("s", []):
                            vals = bar.get("v")
                            if vals and len(vals) >= 5 and vals[0] is not None:
                                bars[int(vals[0])] = vals
                elif method == "series_completed":
                    df = parse_tv_index_bars(alias.upper(), bars)
                    return df, None if not df.empty else "empty"
                elif method in ("symbol_error", "series_error"):
                    return pd.DataFrame(columns=INDEX_COLS), f"{method}: {str(params)[:120]}"
        df = parse_tv_index_bars(alias.upper(), bars)
        return df, None if not df.empty else "timeout"
    except (OSError, ValueError, RuntimeError, TimeoutError, json.JSONDecodeError) as exc:
        return pd.DataFrame(columns=INDEX_COLS), f"{type(exc).__name__}: {exc}"
    finally:
        if ws is not None:
            with contextlib.suppress(OSError):
                ws.close()


def fetch_and_save_indices(
    out_dir: Path,
    timeframes: tuple[str, ...] = ("1d", "1h", "30m", "15m"),
    aliases: tuple[str, ...] = ("IHSG", "LQ45", "IDX30"),
) -> dict[str, dict[str, Any]]:
    """Fetch real IHSG/LQ45/IDX30 across timeframes and persist parquet files."""
    out_dir.mkdir(parents=True, exist_ok=True)
    summary: dict[str, dict[str, Any]] = {}
    for tf in timeframes:
        frames: list[pd.DataFrame] = []
        info: dict[str, Any] = {}
        for alias in aliases:
            df, err = fetch_tv_index(alias, tf)
            if err is None and not df.empty:
                frames.append(df)
                info[alias] = {
                    "rows": len(df),
                    "min": str(df["date"].min()),
                    "max": str(df["date"].max()),
                    "last_close": round(float(df["close"].iloc[-1]), 3),
                }
            else:
                info[alias] = {"error": err}
        if frames:
            merged = pd.concat(frames, ignore_index=True).sort_values(["symbol", "ts_utc"]).reset_index(drop=True)
            merged.to_parquet(out_dir / f"indices_{tf}.parquet", index=False)
        summary[tf] = info
    return summary
