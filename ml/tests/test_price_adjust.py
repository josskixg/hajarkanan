"""Unit tests for TradingView daily adjustment and intraday scale repair."""

from __future__ import annotations

import pandas as pd
import pytest

from hajarkanan_ml.price_adjust import (
    apply_tv_daily_adjustment,
    build_daily_reference,
    clean_intraday_bars,
)


def test_apply_tv_daily_adjustment_split_transient_and_fallback() -> None:
    daily = pd.DataFrame(
        [
            {
                "symbol": "SPLIT",
                "date": "2021-05-21",
                "close": 900.0,
                "adj_close": 900.0,
            },
            {
                "symbol": "SPLIT",
                "date": "2021-05-24",
                "close": 1000.0,
                "adj_close": 1000.0,
            },
            {
                "symbol": "SPLIT",
                "date": "2021-05-25",
                "close": 1020.0,
                "adj_close": 1020.0,
            },
            {
                "symbol": "SPLIT",
                "date": "2021-05-27",
                "close": 510.0,
                "adj_close": 510.0,
            },
            {
                "symbol": "GLITCH",
                "date": "2021-06-01",
                "close": 100.0,
                "adj_close": 90.0,
            },
            {
                "symbol": "GLITCH",
                "date": "2021-06-02",
                "close": 110.0,
                "adj_close": 99.0,
            },
            {
                "symbol": "GLITCH",
                "date": "2021-06-03",
                "close": 120.0,
                "adj_close": 108.0,
            },
            {
                "symbol": "GLITCH",
                "date": "2021-06-04",
                "close": 130.0,
                "adj_close": 117.0,
            },
            {
                "symbol": "NO_TV",
                "date": "2021-06-01",
                "close": 100.0,
                "adj_close": 80.0,
            },
        ]
    )
    tv = pd.DataFrame(
        [
            {"symbol": "SPLIT", "date": "2021-05-24", "close": 500.0},
            {"symbol": "SPLIT", "date": "2021-05-25", "close": 510.0},
            {"symbol": "SPLIT", "date": "2021-05-27", "close": 510.0},
            {"symbol": "GLITCH", "date": "2021-06-01", "close": 50.0},
            {"symbol": "GLITCH", "date": "2021-06-02", "close": 55.0},
            {"symbol": "GLITCH", "date": "2021-06-03", "close": 30.0},
            {"symbol": "GLITCH", "date": "2021-06-04", "close": 65.0},
        ]
    )
    out = apply_tv_daily_adjustment(daily, tv)
    split = out[out["symbol"] == "SPLIT"].set_index("date")["adj_close"]
    assert split["2021-05-21"] == pytest.approx(450.0)
    assert split["2021-05-25"] == pytest.approx(510.0)
    assert split["2021-05-27"] == pytest.approx(510.0)

    glitch = out[out["symbol"] == "GLITCH"].set_index("date")["adj_close"]
    assert glitch.tolist() == pytest.approx([50.0, 55.0, 60.0, 65.0])
    no_tv = out[out["symbol"] == "NO_TV"].iloc[0]["adj_close"]
    assert no_tv == pytest.approx(80.0)


def test_build_daily_reference_prefers_adjusted_daily_rows() -> None:
    daily = pd.DataFrame(
        [
            {
                "symbol": "TEST",
                "date": "2026-07-08",
                "open": 100.0,
                "high": 110.0,
                "low": 90.0,
                "close": 100.0,
                "adj_close": 50.0,
                "volume": 1000.0,
            }
        ]
    )
    tv = pd.DataFrame(
        [
            {
                "symbol": "TEST",
                "date": "2026-07-07",
                "open": 90.0,
                "high": 92.0,
                "low": 88.0,
                "close": 90.0,
                "volume": 1500.0,
            },
            {
                "symbol": "TEST",
                "date": "2026-07-08",
                "open": 50.0,
                "high": 55.0,
                "low": 45.0,
                "close": 50.0,
                "volume": 2000.0,
            },
        ]
    )
    ref = build_daily_reference(daily, tv).set_index("date")
    assert len(ref) == 2
    assert ref.loc["2026-07-08", "open"] == pytest.approx(50.0)
    assert ref.loc["2026-07-08", "volume"] == pytest.approx(2000.0)
    assert ref.loc["2026-07-07", "close"] == pytest.approx(90.0)


def test_clean_intraday_bars_repairs_scale_and_preserves_partial_day() -> None:
    bars = pd.DataFrame(
        [
            {
                "symbol": "GLITCH",
                "ts_utc": 100,
                "date": "2026-07-08",
                "open": 50.0,
                "high": 55.0,
                "low": 45.0,
                "close": 52.0,
                "volume": 1000.0,
                "value_idr": 52000.0,
                "source": "tradingview_1h",
            },
            {
                "symbol": "GLITCH",
                "ts_utc": 200,
                "date": "2026-07-08",
                "open": 52.0,
                "high": 55.0,
                "low": 50.0,
                "close": 52.5,
                "volume": 500.0,
                "value_idr": 26250.0,
                "source": "tradingview_1h",
            },
            {
                "symbol": "GLITCH",
                "ts_utc": 300,
                "date": "2026-07-08",
                "open": 99.0,
                "high": 99.0,
                "low": 99.0,
                "close": 99.0,
                "volume": 10.0,
                "value_idr": 990.0,
                "source": "yahoo_1h",
            },
            {
                "symbol": "YONLY",
                "ts_utc": 100,
                "date": "2026-07-08",
                "open": 10.0,
                "high": 10.0,
                "low": 10.0,
                "close": 10.0,
                "volume": 5.0,
                "value_idr": 50.0,
                "source": "yahoo_1h",
            },
            {
                "symbol": "GLITCH",
                "ts_utc": 400,
                "date": "2026-07-11",
                "open": 10.0,
                "high": 10.0,
                "low": 10.0,
                "close": 10.0,
                "volume": 5.0,
                "value_idr": 50.0,
                "source": "tradingview_1h",
            },
            {
                "symbol": "ZERO",
                "ts_utc": 100,
                "date": "2026-07-08",
                "open": 10.0,
                "high": 10.0,
                "low": 10.0,
                "close": 10.0,
                "volume": 0.0,
                "value_idr": 0.0,
                "source": "tradingview_1h",
            },
            {
                "symbol": "PARTIAL",
                "ts_utc": 100,
                "date": "2026-07-09",
                "open": 100.0,
                "high": 101.0,
                "low": 94.0,
                "close": 95.0,
                "volume": 200.0,
                "value_idr": 19000.0,
                "source": "tradingview_1h",
            },
        ]
    )
    ref = pd.DataFrame(
        [
            {
                "symbol": "GLITCH",
                "date": "2026-07-08",
                "open": 100.0,
                "high": 110.0,
                "low": 90.0,
                "close": 105.0,
            },
            {
                "symbol": "PARTIAL",
                "date": "2026-07-09",
                "open": 100.0,
                "high": 101.0,
                "low": 94.0,
                "close": 100.0,
            },
        ]
    )
    out = clean_intraday_bars(bars, ref)
    assert "YONLY" in set(out["symbol"])
    assert "ZERO" not in set(out["symbol"])
    assert "2026-07-11" not in set(out["date"])
    glitch = out[out["symbol"] == "GLITCH"].sort_values("ts_utc")
    assert glitch["open"].tolist() == pytest.approx([100.0, 104.0])
    assert glitch["close"].tolist() == pytest.approx([104.0, 105.0])
    assert glitch["volume"].tolist() == pytest.approx([500.0, 250.0])
    assert glitch["value_idr"].tolist() == pytest.approx([52000.0, 26250.0])
    partial = out[out["symbol"] == "PARTIAL"].iloc[0]
    assert partial["close"] == pytest.approx(95.0)
    assert partial["volume"] == pytest.approx(200.0)


def test_merge_bar_frames_applies_tv_daily_for_single_source() -> None:
    from hajarkanan_ml.storage import merge_bar_frames

    idx_only = pd.DataFrame(
        [
            {"symbol": "BBCA", "date": "2021-05-24", "open": 33000.0, "high": 33200.0, "low": 32800.0, "close": 33000.0, "adj_close": 33000.0, "volume": 1e6, "value_idr": 3.3e10, "value_source": "idx_official", "data_source": "idx_import"},
        ]
    )
    tv = pd.DataFrame([{"symbol": "BBCA", "date": "2021-05-24", "close": 6600.0}])
    merged = merge_bar_frames(pd.DataFrame(), idx_only, tv_daily_df=tv)
    assert merged.iloc[0]["adj_close"] == pytest.approx(6600.0)

