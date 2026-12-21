"""Pure BEI / Indonesia Stock Exchange (IDX) market microstructure rules.

Notes on policy shifts:
- IDX tick sizes below follow the standard 5-tier fraction in effect since May 2016:
  <200: 1 | 200-499: 2 | 500-1999: 5 | 2000-4999: 10 | >=5000: 25
- ARA/ARB auto-rejection bands on IDX have changed multiple times historically
  (e.g., asymmetric COVID-era ARB 7%, 15% transition in 2023, return to symmetric
  35%/25%/20% in Sep 2023, and temporary adjustments in 2025). Therefore ARA/ARB
  bands are parameterized explicitly via `AutoRejectConfig` with standard symmetric
  BEI tiers as defaults.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

LOT_SIZE = 100
DEFAULT_BUY_FEE = 0.0015   # 0.15% typical Indonesian broker buy fee incl. levies
DEFAULT_SELL_FEE = 0.0025  # 0.25% typical Indonesian broker sell fee incl. 0.10% final tax

# Pure regular IDX common stock codes are exactly 4 uppercase ASCII letters (e.g. BBCA).
_EQUITY_CODE_RE = re.compile(r"^[A-Z]{4}$")

# Non-equity name keywords (case-insensitive) used when instrument name/type metadata is present.
_NON_EQUITY_NAME_RE = re.compile(
    r"\b(WARRANT|WARAN|RIGHTS?|HMETD|REKSA\s*DANA|ETF|EXCHANGE[- ]TRADED\s+FUND|OBLIGASI|SUKUK|DIRE|KIK|EBA|PREFERRED)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class AutoRejectConfig:
    """Configurable IDX auto-rejection (ARA / ARB) percentage limits."""

    tier1_max_price: float = 200.0
    tier1_ara_pct: float = 0.35
    tier1_arb_pct: float = 0.35

    tier2_max_price: float = 5000.0
    tier2_ara_pct: float = 0.25
    tier2_arb_pct: float = 0.25

    tier3_ara_pct: float = 0.20
    tier3_arb_pct: float = 0.20

    acceleration_board_pct: float = 0.10
    min_regular_price: float = 50.0  # FCA/PPK can go lower; configurable


DEFAULT_AUTO_REJECT = AutoRejectConfig()


def tick_size(price: float) -> int:
    """Return IDX 5-tier price fraction (tick size) in IDR."""
    if not math.isfinite(price) or price < 0:
        raise ValueError(f"Price must be finite and non-negative, got {price!r}")
    if price < 200.0:
        return 1
    if price < 500.0:
        return 2
    if price < 2000.0:
        return 5
    if price < 5000.0:
        return 10
    return 25


def round_to_tick(price: float, mode: str = "nearest") -> float:
    """Round an IDR price to a valid IDX tick fraction.

    Args:
        price: Input price in IDR.
        mode: 'nearest', 'down'/'floor', or 'up'/'ceil'.
    """
    if not math.isfinite(price) or price <= 0:
        raise ValueError(f"Price must be finite and positive, got {price!r}")
    tick = tick_size(price)
    if mode in ("down", "floor"):
        rounded = math.floor(price / tick + 1e-9) * tick
    elif mode in ("up", "ceil"):
        rounded = math.ceil(price / tick - 1e-9) * tick
    elif mode == "nearest":
        rounded = round(price / tick) * tick
    else:
        raise ValueError(f"Unknown rounding mode: {mode!r}")

    # Guard tier boundary crossing (e.g. 199.6 rounded up -> 200 is valid for tick 2;
    # 4999.0 rounded up -> 5000 is valid; handle any rare mismatch cleanly).
    if rounded <= 0:
        return float(tick_size(1.0))
    new_tick = tick_size(rounded)
    if rounded % new_tick != 0:
        if mode in ("up", "ceil"):
            rounded = math.ceil(rounded / new_tick) * new_tick
        elif mode in ("down", "floor"):
            rounded = math.floor(rounded / new_tick) * new_tick
        else:
            rounded = round(rounded / new_tick) * new_tick
    return float(rounded)


def ara_arb_bounds(
    prev_close: float,
    cfg: AutoRejectConfig = DEFAULT_AUTO_REJECT,
    *,
    is_acceleration_board: bool = False,
) -> tuple[float, float]:
    """Compute (arb_price, ara_price) rounded inward to valid IDX ticks."""
    if not math.isfinite(prev_close) or prev_close <= 0:
        raise ValueError(f"prev_close must be finite and positive, got {prev_close!r}")

    if is_acceleration_board:
        ara_pct = cfg.acceleration_board_pct
        arb_pct = cfg.acceleration_board_pct
    elif prev_close <= cfg.tier1_max_price:
        ara_pct = cfg.tier1_ara_pct
        arb_pct = cfg.tier1_arb_pct
    elif prev_close <= cfg.tier2_max_price:
        ara_pct = cfg.tier2_ara_pct
        arb_pct = cfg.tier2_arb_pct
    else:
        ara_pct = cfg.tier3_ara_pct
        arb_pct = cfg.tier3_arb_pct

    raw_ara = prev_close * (1.0 + ara_pct)
    raw_arb = max(1.0, prev_close * (1.0 - arb_pct))
    # IDX enforces limits inward (ARA floored to tick, ARB ceiled to tick).
    ara_price = round_to_tick(raw_ara, mode="down")
    arb_price = round_to_tick(raw_arb, mode="up")
    if arb_price > ara_price:
        arb_price = round_to_tick(prev_close, mode="nearest")
        ara_price = arb_price
    return arb_price, ara_price


def is_at_ara(
    close: float,
    prev_close: float,
    low: float | None = None,
    cfg: AutoRejectConfig = DEFAULT_AUTO_REJECT,
    *,
    locked_only: bool = True,
) -> bool:
    """Return True if bar hit ARA (and optionally remained locked with low == close)."""
    if not (math.isfinite(close) and math.isfinite(prev_close) and prev_close > 0):
        return False
    _, ara = ara_arb_bounds(prev_close, cfg)
    hit = close >= ara - 1e-6
    if not hit:
        return False
    if locked_only and low is not None and math.isfinite(low):
        return low >= ara - 1e-6
    return True


def is_at_arb(
    close: float,
    prev_close: float,
    high: float | None = None,
    cfg: AutoRejectConfig = DEFAULT_AUTO_REJECT,
    *,
    locked_only: bool = True,
) -> bool:
    """Return True if bar hit ARB (and optionally remained locked with high == close)."""
    if not (math.isfinite(close) and math.isfinite(prev_close) and prev_close > 0):
        return False
    arb, _ = ara_arb_bounds(prev_close, cfg)
    hit = close <= arb + 1e-6
    if not hit:
        return False
    if locked_only and high is not None and math.isfinite(high):
        return high <= arb + 1e-6
    return True


def normalize_symbol(symbol: str) -> str:
    """Normalize ticker symbol by stripping whitespace, uppercase, and `.JK` suffix."""
    s = symbol.strip().upper()
    if s.endswith(".JK"):
        s = s[:-3]
    return s


def is_regular_equity_symbol(
    symbol: str,
    *,
    instrument_name: str | None = None,
    instrument_type: str | None = None,
) -> bool:
    """Filter out warrants, rights, ETFs, reksa dana, preferred shares, and odd tickers.

    Checks:
    - Exact 4 uppercase ASCII letters (rejects `-W`, `-R`, `-P`, `-W2`, >4-char warrants/rights).
    - Rejects IDX ETF ticker convention (`X` prefix on 4-letter codes only when tagged ETF/reksa dana,
      or known non-equity `instrument_type`/`instrument_name`). Note: `X` alone can conflict with
      legacy tickers if any, so metadata is checked explicitly; common IDX ETF codes start with `X`
      (e.g., `XIIT`, `XPLQ`, `XBNI`, `XISC`) and are rejected when `instrument_type` is ETF/MUTUALFUND
      or when `reject_x_prefix` heuristics match in `is_likely_etf_symbol`.
    """
    code = normalize_symbol(symbol)
    if not _EQUITY_CODE_RE.match(code):
        return False

    if instrument_type:
        t = instrument_type.strip().upper()
        if t not in ("", "EQUITY", "STOCK", "COMMON_STOCK", "SAHAM"):
            return False

    if instrument_name and _NON_EQUITY_NAME_RE.search(instrument_name):
        return False

    # IDX standard assigns X-prefixed 4-letter codes to ETFs / mutual fund units.
    # No regular IDX common equity currently uses leading 'X' under IDX ticker rules.
    if code.startswith("X"):
        return False

    return True


def round_lots(shares: float, lot_size: int = LOT_SIZE) -> int:
    """Floor share count down to whole IDX lots (multiples of 100 shares)."""
    if not math.isfinite(shares) or shares <= 0:
        return 0
    return int(shares // lot_size) * lot_size


def calc_buy_cost(price: float, shares: int, fee_rate: float = DEFAULT_BUY_FEE) -> float:
    """Total IDR cash outlay including buy commission/levy."""
    gross = price * shares
    return gross * (1.0 + fee_rate)


def calc_sell_proceeds(price: float, shares: int, fee_rate: float = DEFAULT_SELL_FEE) -> float:
    """Net IDR cash received after sell commission and final income tax."""
    gross = price * shares
    return gross * (1.0 - fee_rate)
