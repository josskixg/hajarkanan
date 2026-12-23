"""Unit tests for exact BEI 1-lot Rp 3,000,000/day portfolio simulator."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from sim_3m_portfolio import _run_nov_plan, calc_lot_order


def test_calc_lot_order_respects_100_shares_and_fee() -> None:
    o = calc_lot_order("BBCA", 9900.0, 1_000_000.0, buy_fee=0.0015)
    assert o["lots"] == 1
    assert o["shares"] == 100
    assert o["gross_idr"] == 990_000
    assert o["buy_fee_idr"] == 1_485
    assert o["total_cost_idr"] == 991_485
    assert o["leftover_idr"] == 8_515
    assert o["skipped"] is None

    # Price where 1 lot + fee exceeds budget must skip cleanly.
    skip = calc_lot_order("UNTR", 25_000.0, 1_000_000.0, buy_fee=0.0015)
    assert skip["lots"] == 0
    assert skip["total_cost_idr"] == 0
    assert skip["skipped"] is not None


def test_run_nov_plan_rolling_vs_flat() -> None:
    rows = [
        {"date": "2026-11-02", "symbol": "AAA", "price": 1000.0, "edge": 0.25, "gross_ret": 0.10},
        {"date": "2026-11-03", "symbol": "BBB", "price": 1000.0, "edge": 0.22, "gross_ret": 0.00},
    ]
    roll = _run_nov_plan(rows, capital=1_000_000.0, max_slots=1, min_edge=0.20, rolling=True)
    flat = _run_nov_plan(rows, capital=1_000_000.0, max_slots=1, min_edge=0.20, rolling=False)
    assert roll["trades_filled"] == 2
    assert roll["trades_won"] == 1
    assert roll["end_equity_idr"] > 1_080_000
    assert flat["end_equity_idr"] == 1_000_000 + flat["total_pnl_idr"]
