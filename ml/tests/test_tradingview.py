"""Tests for TradingView scanner fundamentals mapping and dividend yield fallback."""

from __future__ import annotations

from typing import Any

import pandas as pd

from hajarkanan_ml.sources import tradingview


def test_build_fundamentals_frame_maps_dividend_yield_fallbacks() -> None:
    symbols = ["BBCA", "GULA", "BBRI"]
    rows_by_ticker = {
        "IDX:BBCA": {
            "name": "BBCA",
            "close": 9500.0,
            "dividends_yield_current": 6.04,
            "dividends_yield": 0,
        },
        "IDX:GULA": {
            "name": "GULA",
            "close": 500.0,
            "dividends_yield_current": None,
            "dividends_yield": 3.2,
        },
    }
    previous = pd.DataFrame(
        [
            {
                "tv_ticker": "IDX:BBRI",
                "symbol": "BBRI",
                "fetched_at": "2026-12-20T00:00:00Z",
                "name": "BBRI",
                "close": 4000.0,
            }
        ]
    )
    df = tradingview.build_fundamentals_frame(
        symbols,
        rows_by_ticker,
        fetched_at="2026-12-20T12:00:00Z",
        previous=previous,
    )
    assert list(df.columns) == tradingview.BASE_COLUMNS
    assert len(df) == 3
    by_sym = df.set_index("symbol")
    assert by_sym.loc["BBCA", "dividend_yield_recent"] == 6.04
    assert by_sym.loc["GULA", "dividend_yield_recent"] == 3.2
    assert by_sym.loc["BBRI", "dividend_yield_recent"] is None or pd.isna(
        by_sym.loc["BBRI", "dividend_yield_recent"]
    )
    assert by_sym.loc["BBRI", "close"] == 4000.0


def test_scanner_fields_map_technical_columns() -> None:
    assert "Value.Traded" in tradingview.QUERY_COLUMNS
    assert "RSI" in tradingview.QUERY_COLUMNS
    assert "Recommend.All" in tradingview.QUERY_COLUMNS
    assert "value_traded" not in tradingview.QUERY_COLUMNS
    rows_by_ticker = {
        "IDX:BBCA": {
            "name": "BBCA",
            "close": 9500.0,
            "Value.Traded": 123456789.0,
            "RSI": 61.5,
            "RSI7": 65.0,
            "MACD.macd": 12.5,
            "MACD.signal": 11.0,
            "ADX": 24.0,
            "ATR": 150.0,
            "Volatility.D": 1.2,
            "Perf.W": 2.3,
            "Perf.YTD": 10.5,
            "Recommend.All": 0.25,
        }
    }
    df = tradingview.build_fundamentals_frame(
        ["BBCA"], rows_by_ticker, fetched_at="2026-12-21T00:00:00Z"
    )
    row = df.iloc[0]
    assert row["value_traded"] == 123456789.0
    assert row["rsi"] == 61.5
    assert row["rsi7"] == 65.0
    assert row["macd_macd"] == 12.5
    assert row["macd_signal"] == 11.0
    assert row["adx"] == 24.0
    assert row["atr"] == 150.0
    assert row["volatility_d"] == 1.2
    assert row["perf_w"] == 2.3
    assert row["perf_ytd"] == 10.5
    assert row["recommend_all"] == 0.25


def test_scan_chunk_falls_back_from_failed_proxy_to_direct(
    monkeypatch: Any,
) -> None:
    calls: list[str | None] = []

    class _Resp:
        status_code = 200

        def __init__(self) -> None:
            self.headers = {"content-type": "application/json"}

        def json(self) -> dict[str, Any]:
            return {"data": [{"s": "IDX:BBCA", "d": [1]}]}

    class _Session:
        def __init__(self, proxy: str | None):
            self.proxy = proxy
            self.closed = False

        def post(self, *args: Any, **kwargs: Any) -> _Resp:
            calls.append(self.proxy)
            if self.proxy is not None:
                raise RuntimeError("proxy failed")
            return _Resp()

        def close(self) -> None:
            self.closed = True

    monkeypatch.setattr(
        tradingview, "_new_tv_session", lambda proxy=None: _Session(proxy)
    )
    sessions: dict[str | None, Any] = {}
    data, idx = tradingview._scan_chunk(
        ["IDX:BBCA"],
        proxy_urls=["http://proxy.invalid:1"],
        sessions=sessions,
        timeout=1.0,
        start_index=0,
    )
    assert data == [{"s": "IDX:BBCA", "d": [1]}]
    assert idx == 1
    assert calls == ["http://proxy.invalid:1", None]
    for session in sessions.values():
        session.close()
