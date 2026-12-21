"""Tests for BEI/IDX market microstructure rules."""

import pytest

from hajarkanan_ml.idx_rules import (
    DEFAULT_AUTO_REJECT,
    DEFAULT_BUY_FEE,
    DEFAULT_SELL_FEE,
    LOT_SIZE,
    AutoRejectConfig,
    ara_arb_bounds,
    calc_buy_cost,
    calc_sell_proceeds,
    is_at_ara,
    is_at_arb,
    is_regular_equity_symbol,
    normalize_symbol,
    round_lots,
    round_to_tick,
    tick_size,
)


@pytest.mark.parametrize(
    "price,expected",
    [
        (50, 1),
        (199, 1),
        (200, 2),
        (498, 2),
        (500, 5),
        (1995, 5),
        (2000, 10),
        (4990, 10),
        (5000, 25),
        (9600, 25),
    ],
)
def test_tick_size_tiers(price: float, expected: int) -> None:
    assert tick_size(price) == expected


def test_round_to_tick_modes() -> None:
    assert round_to_tick(9612, mode="nearest") == 9600
    assert round_to_tick(9613, mode="nearest") == 9625
    assert round_to_tick(9612, mode="down") == 9600
    assert round_to_tick(9612, mode="up") == 9625
    assert round_to_tick(199.6, mode="up") == 200
    assert round_to_tick(501, mode="down") == 500


def test_ara_arb_bounds_standard_symmetric() -> None:
    # Tier 1 (<=200): 35%
    arb, ara = ara_arb_bounds(100.0, DEFAULT_AUTO_REJECT)
    assert arb == 65.0
    assert ara == 135.0

    # Tier 2 (201..5000): 25%
    arb, ara = ara_arb_bounds(1000.0, DEFAULT_AUTO_REJECT)
    assert arb == 750.0
    assert ara == 1250.0

    # Tier 3 (>5000): 20%
    arb, ara = ara_arb_bounds(10000.0, DEFAULT_AUTO_REJECT)
    assert arb == 8000.0
    assert ara == 12000.0

    # Inward rounding check on odd prices
    arb, ara = ara_arb_bounds(505.0, DEFAULT_AUTO_REJECT)
    assert ara % tick_size(ara) == 0
    assert arb % tick_size(arb) == 0
    assert ara <= 505.0 * 1.25
    assert arb >= 505.0 * 0.75


def test_ara_arb_asymmetric_config_and_lock_check() -> None:
    covid_cfg = AutoRejectConfig(tier2_ara_pct=0.25, tier2_arb_pct=0.07)
    arb, ara = ara_arb_bounds(1000.0, covid_cfg)
    assert arb == 930.0
    assert ara == 1250.0

    assert is_at_ara(1250.0, 1000.0, low=1250.0, cfg=covid_cfg, locked_only=True) is True
    assert is_at_ara(1250.0, 1000.0, low=1200.0, cfg=covid_cfg, locked_only=True) is False
    assert is_at_ara(1250.0, 1000.0, low=1200.0, cfg=covid_cfg, locked_only=False) is True

    assert is_at_arb(930.0, 1000.0, high=930.0, cfg=covid_cfg, locked_only=True) is True
    assert is_at_arb(930.0, 1000.0, high=960.0, cfg=covid_cfg, locked_only=True) is False


def test_lots_and_fees() -> None:
    assert LOT_SIZE == 100
    assert round_lots(350) == 300
    assert round_lots(99) == 0
    assert calc_buy_cost(1000.0, 100, DEFAULT_BUY_FEE) == pytest.approx(100_150.0)
    assert calc_sell_proceeds(1000.0, 100, DEFAULT_SELL_FEE) == pytest.approx(99_750.0)


@pytest.mark.parametrize(
    "sym,name,expected",
    [
        ("BBCA", "Bank Central Asia Tbk", True),
        ("bbca.jk", None, True),
        ("BBCA-W", "Warrant", False),
        ("BBRI-R", "Rights", False),
        ("GOTO-W2", None, False),
        ("XBNI", "Reksa Dana ETF BNI", False),
        ("XPLQ", None, False),
        ("ABCD", "Waran Seri I ABCD", False),
        ("TOOLONG", None, False),
    ],
)
def test_regular_equity_filter(sym: str, name: str | None, expected: bool) -> None:
    assert is_regular_equity_symbol(sym, instrument_name=name) is expected


def test_normalize_symbol() -> None:
    assert normalize_symbol("  tlkm.jk ") == "TLKM"
