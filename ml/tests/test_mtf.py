"""Unit tests for multi-timeframe parsing, session-aware resampling, and incremental dedup."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pandas as pd

from hajarkanan_ml.mtf import (
    drop_zero_volume_bars,
    merge_dedup_bars,
    parse_yahoo_intraday,
    resample_4h_idx,
    resample_daily_period,
)

WIB = timezone(timedelta(hours=7))


def _ts(y: int, m: int, d: int, hh: int, mm: int = 0) -> int:
    return int(datetime(y, m, d, hh, mm, tzinfo=WIB).timestamp())


def test_parse_yahoo_intraday_and_resample_4h() -> None:
    payload = {
        "chart": {
            "result": [
                {
                    "timestamp": [
                        _ts(2026, 12, 18, 9),
                        _ts(2026, 12, 18, 10),
                        _ts(2026, 12, 18, 13),
                        _ts(2026, 12, 18, 15),
                    ],
                    "indicators": {
                        "quote": [
                            {
                                "open": [100, 102, 105, 104],
                                "high": [103, 106, 107, 109],
                                "low": [99, 101, 103, 104],
                                "close": [102, 105, 104, 108],
                                "volume": [1000, 2000, 1500, 2500],
                            }
                        ]
                    },
                }
            ]
        }
    }
    df1h = parse_yahoo_intraday("BBCA.JK", payload, "1h")
    assert len(df1h) == 4
    assert list(df1h["symbol"].unique()) == ["BBCA"]

    df4h = resample_4h_idx(df1h)
    assert len(df4h) == 2
    s1, s2 = df4h.iloc[0], df4h.iloc[1]
    assert (
        s1["open"] == 100
        and s1["high"] == 106
        and s1["low"] == 99
        and s1["close"] == 105
        and s1["volume"] == 3000
    )
    assert (
        s2["open"] == 105
        and s2["high"] == 109
        and s2["low"] == 103
        and s2["close"] == 108
        and s2["volume"] == 4000
    )


def test_resample_daily_period_weekly_and_monthly() -> None:
    df1d = pd.DataFrame(
        [
            {
                "symbol": "BBCA",
                "date": "2026-12-01",
                "open": 100,
                "high": 110,
                "low": 95,
                "close": 105,
                "adj_close": 105,
                "volume": 100,
                "value_idr": 10500,
            },
            {
                "symbol": "BBCA",
                "date": "2026-12-02",
                "open": 105,
                "high": 112,
                "low": 104,
                "close": 111,
                "adj_close": 111,
                "volume": 200,
                "value_idr": 22200,
            },
            {
                "symbol": "BBCA",
                "date": "2026-12-08",
                "open": 112,
                "high": 115,
                "low": 108,
                "close": 109,
                "adj_close": 109,
                "volume": 150,
                "value_idr": 16350,
            },
        ]
    )
    w = resample_daily_period(df1d, "1w")
    assert len(w) == 2
    assert w.iloc[0]["close"] == 111 and w.iloc[0]["volume"] == 300
    mo = resample_daily_period(df1d, "1mo")
    assert len(mo) == 1
    assert (
        mo.iloc[0]["open"] == 100
        and mo.iloc[0]["high"] == 115
        and mo.iloc[0]["low"] == 95
        and mo.iloc[0]["close"] == 109
        and mo.iloc[0]["volume"] == 450
    )


def test_merge_dedup_prefers_incoming() -> None:
    old = pd.DataFrame(
        [
            {"symbol": "BBCA", "ts_utc": 100, "close": 10},
            {"symbol": "BBCA", "ts_utc": 200, "close": 20},
        ]
    )
    new = pd.DataFrame(
        [
            {"symbol": "BBCA", "ts_utc": 200, "close": 25},
            {"symbol": "BBCA", "ts_utc": 300, "close": 30},
        ]
    )
    merged = merge_dedup_bars(old, new, ["symbol", "ts_utc"])
    assert len(merged) == 3
    assert merged.loc[merged["ts_utc"] == 200, "close"].iloc[0] == 25


def test_zero_volume_intraday_bars_are_dropped() -> None:
    payload = {
        "chart": {
            "result": [
                {
                    "timestamp": [_ts(2026, 12, 18, 9), _ts(2026, 12, 18, 10)],
                    "indicators": {
                        "quote": [
                            {
                                "open": [100, 102],
                                "high": [101, 103],
                                "low": [99, 101],
                                "close": [100, 103],
                                "volume": [0, 500],
                            }
                        ]
                    },
                }
            ]
        }
    }
    parsed = parse_yahoo_intraday("BBCA.JK", payload, "1h")
    assert len(parsed) == 1 and parsed.iloc[0]["volume"] == 500
    df = pd.DataFrame([{"volume": 0}, {"volume": 10}, {"volume": None}])
    cleaned = drop_zero_volume_bars(df)
    assert len(cleaned) == 1 and cleaned.iloc[0]["volume"] == 10
