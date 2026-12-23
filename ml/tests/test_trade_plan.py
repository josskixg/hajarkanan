"""Tests for BEI tick-aligned Entry At / BEP / SL / TP trade plan math."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from hajarkanan_ml.idx_rules import ara_arb_bounds, tick_size
from hajarkanan_ml.trade_plan import build_trade_plan, compute_atr14_map


def test_build_trade_plan_respects_bei_ticks_and_bounds() -> None:
    for entry, strat, atr in [
        (113.0, "bpjs_clean_16", 6.5),
        (292.0, "bsjp_idx_c2c", 14.0),
        (780.0, "bsjp_idx_09", 28.0),
        (2860.0, "bsjp_idx_09", 110.0),
        (7950.0, "bsjp_idx_09", 260.0),
    ]:
        plan = build_trade_plan(entry, strat, atr_14=atr, capital_idr=3_000_000.0)
        arb, ara = ara_arb_bounds(plan["entry_at"])
        for key in ("entry_at", "bep_price", "stop_loss", "tp1", "tp2"):
            px = plan[key]
            assert px % tick_size(px) == 0, f"{key}={px} not aligned to tick {tick_size(px)}"
        assert arb <= plan["stop_loss"] < plan["entry_at"]
        assert plan["entry_at"] < plan["bep_price"] <= plan["tp1"] <= plan["tp2"] <= ara
        assert plan["rr_net_tp2"] >= plan["rr_net_tp1"]
        assert plan["risk_idr"] <= 0
        assert plan["reward_tp1_idr"] > 0


def test_build_trade_plan_invalid_price_raises() -> None:
    with pytest.raises(ValueError, match="Invalid entry_price"):
        build_trade_plan(0.0, "bsjp_idx_09")
    with pytest.raises(ValueError, match="Invalid entry_price"):
        build_trade_plan(float("nan"), "bsjp_idx_09")


def test_compute_atr14_map_causal_values() -> None:
    dates = pd.date_range("2026-11-01", periods=20, freq="B").strftime("%Y-%m-%d")
    df = pd.DataFrame(
        {
            "symbol": ["BBCA"] * 20,
            "date": dates,
            "high": np.linspace(1010, 1105, 20),
            "low": np.linspace(990, 1085, 20),
            "close": np.linspace(1000, 1095, 20),
        }
    )
    atr_map = compute_atr14_map(df)
    assert "BBCA" in atr_map
    assert atr_map["BBCA"]["atr_14"] == pytest.approx(20.0, abs=0.5)
    assert atr_map["BBCA"]["prev_close"] == pytest.approx(1095.0)
