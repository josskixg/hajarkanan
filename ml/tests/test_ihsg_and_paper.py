"""Tests for IHSG index parser, causal regime/RS features, and shadow paper ledger."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from hajarkanan_ml.ihsg_features import IHSG_FEATURE_NAMES
from hajarkanan_ml.mtf_features import build_mtf_panel
from hajarkanan_ml.paper_track import (
    ROUND_TRIP_COST,
    filter_actionable_signals,
    load_ledger,
    record_signals,
    settle_open_trades,
    summarize_ledger,
)
from hajarkanan_ml.sources.ihsg import parse_tv_index_bars


def test_parse_tv_index_bars_accepts_5_element_ohlc() -> None:
    raw = {
        1797904800: [1797904800.0, 5193.0, 5198.0, 5156.0, 5173.4],
        1797908400: [1797908400.0, 5173.4, 5180.0, 5160.0, 5170.0, 0.0],
    }
    df = parse_tv_index_bars("IHSG", raw)
    assert len(df) == 2
    assert list(df["symbol"]) == ["IHSG", "IHSG"]
    assert df.iloc[0]["close"] == 5173.4


def test_mtf_features_with_ihsg_are_strictly_causal() -> None:
    rng = np.random.default_rng(11)
    dates = pd.bdate_range("2025-01-02", periods=90).strftime("%Y-%m-%d")
    bars, idx_rows = [], []
    p_i = 7000.0
    for d in dates:
        p_i *= 1.0 + rng.normal(0.0, 0.008)
        idx_rows.append({"symbol": "IHSG", "date": d, "open": p_i, "high": p_i * 1.01, "low": p_i * 0.99, "close": p_i, "volume": 0.0})
        idx_rows.append({"symbol": "LQ45", "date": d, "open": p_i / 8, "high": p_i / 7.9, "low": p_i / 8.1, "close": p_i / 8, "volume": 0.0})
        for sym in ("AAA", "BBB"):
            c = 1000.0 * (1.0 + rng.normal(0.0, 0.02))
            bars.append({"symbol": sym, "date": d, "open": c, "high": c * 1.02, "low": c * 0.98, "close": c, "volume": 1e6, "value_idr": 1e9})
    bars_df = pd.DataFrame(bars)
    idx_df = pd.DataFrame(idx_rows)
    base, cols = build_mtf_panel(bars_df, idx_df, key_col="date", use_ihsg=True)
    assert all(c in cols for c in IHSG_FEATURE_NAMES)

    cutoff = dates[60]
    bars_mod = bars_df.copy()
    idx_mod = idx_df.copy()
    bars_mod.loc[bars_mod["date"] > cutoff, ["open", "high", "low", "close"]] *= 3.0
    idx_mod.loc[idx_mod["date"] > cutoff, ["open", "high", "low", "close"]] *= 0.4
    mod, _ = build_mtf_panel(bars_mod, idx_mod, key_col="date", use_ihsg=True)

    b_past = base[base["date"] <= cutoff][cols].reset_index(drop=True)
    m_past = mod[mod["date"] <= cutoff][cols].reset_index(drop=True)
    pd.testing.assert_frame_equal(b_past, m_past, atol=1e-6, rtol=1e-6)


def test_paper_trade_ledger_records_and_settles_causally(tmp_path: Path) -> None:
    lp = tmp_path / "ledger.json"
    added = record_signals(
        lp,
        [{"symbol": "BBCA", "dt_wib": "2026-12-21 15:00:00", "close": 10000.0, "p_brk": 0.78, "p_crash": 0.12, "ihsg_trend_up": 1.0}],
        timeframe="1h",
        horizon_bars=2,
    )
    assert added == 1
    assert record_signals(lp, [{"symbol": "BBCA", "dt_wib": "2026-12-21 15:00:00", "close": 10000.0}], timeframe="1h", horizon_bars=2) == 0

    bars = pd.DataFrame(
        [
            {"symbol": "BBCA", "dt_wib": "2026-12-21 15:00:00", "open": 9950.0},
            {"symbol": "BBCA", "dt_wib": "2026-12-21 16:00:00", "open": 10000.0},
            {"symbol": "BBCA", "dt_wib": "2026-12-22 09:00:00", "open": 10200.0},
            {"symbol": "BBCA", "dt_wib": "2026-12-22 10:00:00", "open": 10500.0},
        ]
    )
    assert settle_open_trades(lp, bars, timeframe="1h") == 1
    entries = load_ledger(lp)
    summ = summarize_ledger(entries)
    assert summ["closed_trades"] == 1
    assert summ["win_rate_net"] == 1.0
    assert entries[0]["exit_reason"] == "TIME"
    assert abs(entries[0]["net_ret"] - (0.05 - ROUND_TRIP_COST)) < 1e-6


def test_filter_and_daily_cap_across_duplicate_runs(tmp_path: Path) -> None:
    sigs = [
        {"symbol": "LOWPX", "dt_wib": "2026-12-21 15:00:00", "close": 90.0, "value_idr": 1e9, "edge_score": 0.90},
        {"symbol": "ILLIQ", "dt_wib": "2026-12-21 15:00:00", "close": 500.0, "value_idr": 1e8, "edge_score": 0.85},
        {"symbol": "ARALCK", "dt_wib": "2026-12-21 15:00:00", "close": 500.0, "value_idr": 2e9, "ara_lock": True, "edge_score": 0.80},
        {"symbol": "BEST1", "dt_wib": "2026-12-21 15:00:00", "close": 1000.0, "value_idr": 2e9, "ihsg_trend_up": 1.0, "edge_score": 0.70},
        {"symbol": "BEST2", "dt_wib": "2026-12-21 15:00:00", "close": 1200.0, "value_idr": 2e9, "ihsg_trend_up": 0.0, "edge_score": 0.65},
        {"symbol": "THIRD", "dt_wib": "2026-12-21 15:00:00", "close": 800.0, "value_idr": 2e9, "ihsg_trend_up": 1.0, "edge_score": 0.55},
    ]
    picked = filter_actionable_signals(sigs, max_per_day=2, min_price=100.0, min_value_idr=5e8, block_ara=True)
    assert [s["symbol"] for s in picked] == ["BEST1", "BEST2"]

    ihsg_only = filter_actionable_signals(sigs, max_per_day=3, require_ihsg_up=True)
    assert [s["symbol"] for s in ihsg_only] == ["BEST1", "THIRD"]

    lp = tmp_path / "cap_ledger.json"
    assert record_signals(lp, picked, timeframe="1h", horizon_bars=3, max_per_day=2) == 2
    # Duplicate and additional same-day same-TF signal are both capped out.
    extra = [
        {"symbol": "BEST1", "dt_wib": "2026-12-21 15:00:00", "close": 1000.0, "value_idr": 2e9},
        {"symbol": "EXTRA", "dt_wib": "2026-12-21 16:00:00", "close": 1100.0, "value_idr": 2e9},
    ]
    assert filter_actionable_signals(extra, max_per_day=2, existing_entries=load_ledger(lp), timeframe="1h") == []
    assert record_signals(lp, extra, timeframe="1h", horizon_bars=3, max_per_day=2) == 0
    # Different timeframe or next date is allowed.
    assert record_signals(lp, [extra[1]], timeframe="4h", horizon_bars=3, max_per_day=2) == 1
    next_day = [{"symbol": "NEXTD", "dt_wib": "2026-12-22 10:00:00", "close": 1100.0, "value_idr": 2e9}]
    assert record_signals(lp, next_day, timeframe="1h", horizon_bars=3, max_per_day=2) == 1

    with pytest.raises(ValueError):
        record_signals(lp, next_day, timeframe="1h", horizon_bars=3, stop_loss_pct=1.2)
    with pytest.raises(ValueError):
        record_signals(lp, next_day, timeframe="1h", horizon_bars=3, take_profit_pct=0.0)


def test_conservative_sl_tp_settlement_rules(tmp_path: Path) -> None:
    lp = tmp_path / "sltp_ledger.json"
    sigs = [
        {"symbol": "TIE", "dt_wib": "2026-12-21 10:00:00", "close": 100.0},
        {"symbol": "GAPDN", "dt_wib": "2026-12-21 10:00:00", "close": 100.0},
        {"symbol": "GAPUP", "dt_wib": "2026-12-21 10:00:00", "close": 100.0},
        {"symbol": "TIMEEX", "dt_wib": "2026-12-21 10:00:00", "close": 100.0},
    ]
    assert record_signals(lp, sigs, timeframe="1h", horizon_bars=2, stop_loss_pct=0.05, take_profit_pct=0.10) == 4
    bars = pd.DataFrame(
        [
            # TIE: bar 0 touches both SL (95) and TP (110) -> SL wins at 95.
            {"symbol": "TIE", "dt_wib": "2026-12-21 11:00:00", "open": 100.0, "high": 115.0, "low": 92.0},
            {"symbol": "TIE", "dt_wib": "2026-12-21 12:00:00", "open": 112.0, "high": 115.0, "low": 110.0},
            {"symbol": "TIE", "dt_wib": "2026-12-21 13:00:00", "open": 114.0, "high": 116.0, "low": 112.0},
            # GAPDN: bar 1 opens at 88 below SL (95) -> fills at 88.
            {"symbol": "GAPDN", "dt_wib": "2026-12-21 11:00:00", "open": 100.0, "high": 102.0, "low": 97.0},
            {"symbol": "GAPDN", "dt_wib": "2026-12-21 12:00:00", "open": 88.0, "high": 94.0, "low": 86.0},
            # GAPUP: bar 1 opens at 120 above TP (110) -> fills strictly at 110.
            {"symbol": "GAPUP", "dt_wib": "2026-12-21 11:00:00", "open": 100.0, "high": 104.0, "low": 99.0},
            {"symbol": "GAPUP", "dt_wib": "2026-12-21 12:00:00", "open": 120.0, "high": 125.0, "low": 118.0},
            # TIMEEX: stays inside SL/TP through bars 0..1 -> exits at bar 2 open (103).
            {"symbol": "TIMEEX", "dt_wib": "2026-12-21 11:00:00", "open": 100.0, "high": 105.0, "low": 97.0},
            {"symbol": "TIMEEX", "dt_wib": "2026-12-21 12:00:00", "open": 101.0, "high": 106.0, "low": 98.0},
            {"symbol": "TIMEEX", "dt_wib": "2026-12-21 13:00:00", "open": 103.0, "high": 108.0, "low": 100.0},
        ]
    )
    assert settle_open_trades(lp, bars, timeframe="1h") == 4
    by_sym = {e["symbol"]: e for e in load_ledger(lp)}
    assert by_sym["TIE"]["exit_reason"] == "SL" and by_sym["TIE"]["exit_price"] == 95.0
    assert by_sym["GAPDN"]["exit_reason"] == "SL" and by_sym["GAPDN"]["exit_price"] == 88.0
    assert by_sym["GAPUP"]["exit_reason"] == "TP" and by_sym["GAPUP"]["exit_price"] == 110.0
    assert by_sym["TIMEEX"]["exit_reason"] == "TIME" and by_sym["TIMEEX"]["exit_price"] == 103.0
    assert abs(by_sym["GAPUP"]["net_ret"] - (0.10 - ROUND_TRIP_COST)) < 1e-6


def _closed_entry(idx: int, day: str, tf: str, net_ret: float, reason: str = "TIME") -> dict:
    return {
        "id": f"{tf}_S{idx}_{day}",
        "timeframe": tf,
        "symbol": f"S{idx}",
        "signal_ts": f"{day} 15:00:00",
        "exit_ts": f"{day} 16:00:00",
        "status": "closed",
        "net_ret": net_ret,
        "exit_reason": reason,
    }


def test_summary_metrics_json_safe_pf_and_readiness_gates() -> None:
    # Zero-loss ledger must produce JSON-safe infinite PF flag (no NaN/Infinity).
    zero_loss = [_closed_entry(i, f"2026-12-{(i % 2) + 1:02d}", "1h", 0.03) for i in range(4)]
    s_zl = summarize_ledger(zero_loss)
    assert s_zl["profit_factor"] is None
    assert s_zl["profit_factor_infinite"] is True
    assert s_zl["ready_for_live"] is False
    json.dumps(s_zl, allow_nan=False)

    # Skewed days verify day_equal_win_rate != raw win_rate_net and worst_day_ret.
    mixed = [
        _closed_entry(1, "2026-12-01", "1d", 0.04, "TP"),
        _closed_entry(2, "2026-12-01", "1d", 0.04, "TP"),
        _closed_entry(3, "2026-12-01", "1d", 0.04, "TP"),
        _closed_entry(4, "2026-12-02", "4h", -0.03, "SL"),
    ]
    s_mix = summarize_ledger(mixed)
    assert s_mix["win_rate_net"] == 0.75
    assert s_mix["day_equal_win_rate"] == 0.5
    assert s_mix["worst_day_ret"] == -0.03
    assert s_mix["profit_factor"] == 4.0
    assert s_mix["unique_days"] == 2
    assert set(s_mix["per_timeframe"].keys()) == {"1d", "4h"}
    assert s_mix["ready_for_live"] is False
    assert any("closed_trades" in r for r in s_mix["readiness_reasons"])
    assert any("unique_days" in r for r in s_mix["readiness_reasons"])

    # PF < 2.0 blocks readiness even with enough trades and days.
    low_pf = [
        _closed_entry(i, f"2026-12-{(i % 10) + 1:02d}", "1h", 0.04 if i < 22 else -0.08)
        for i in range(30)
    ]
    s_lpf = summarize_ledger(low_pf)
    assert s_lpf["profit_factor"] == 1.375
    assert s_lpf["ready_for_live"] is False
    assert any("profit_factor" in r for r in s_lpf["readiness_reasons"])

    # 30 trades across 10 days: 24 wins (+0.05) and 6 losses (-0.03) -> passes all gates.
    passing = [
        _closed_entry(i, f"2026-12-{(i % 10) + 1:02d}", "1h", 0.05 if i < 24 else -0.03)
        for i in range(30)
    ]
    s_ok = summarize_ledger(passing)
    assert s_ok["closed_trades"] == 30
    assert s_ok["unique_days"] == 10
    assert s_ok["profit_factor"] > 2.0
    assert s_ok["avg_net_ret"] > 0.02
    assert s_ok["wilson_ci_95_low"] > 0.55
    assert s_ok["ready_for_live"] is True
    assert s_ok["readiness_reasons"] == []
    json.dumps(s_ok, allow_nan=False)
