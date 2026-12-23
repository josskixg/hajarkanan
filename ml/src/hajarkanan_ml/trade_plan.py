"""BEI tick-aligned Entry, Stop Loss, Take Profit, and Break-Even trade plan builder.

Note on evidence discipline:
- ATR-14 and OHLC bounds are measured directly from curated bars (VERIFIED).
- SL/TP multipliers are explicit risk-management templates (ASSUMED), not direct
  price predictions from the binary classification models.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from hajarkanan_ml.idx_rules import (
    DEFAULT_BUY_FEE,
    DEFAULT_SELL_FEE,
    LOT_SIZE,
    ara_arb_bounds,
    round_to_tick,
    tick_size,
)

# Strategy risk templates: (sl_atr_mult, sl_min_pct, sl_max_pct, tp1_r, tp2_r, label)
STRATEGY_TEMPLATES: dict[str, tuple[float, float, float, float, float, str]] = {
    "bsjp_idx_09": (1.0, 0.015, 0.045, 1.5, 2.5, "BSJP 16:00->09:00 BEI"),
    "bsjp_idx_c2c": (1.3, 0.025, 0.070, 1.6, 2.6, "BSJP 16:00->16:00 BEI"),
    "bpjs_clean_16": (1.1, 0.020, 0.055, 1.5, 2.5, "BPJS 10:00->16:00"),
}
DEFAULT_TEMPLATE = (1.2, 0.020, 0.060, 1.5, 2.5, "Daily Risk Template")


def compute_atr14_map(bars_daily: pd.DataFrame) -> dict[str, dict[str, float]]:
    """Compute latest causal ATR-14 (IDR and % of close) per symbol from daily OHLC bars."""
    if bars_daily.empty:
        return {}
    df = bars_daily[["symbol", "date", "high", "low", "close"]].copy()
    df["symbol"] = df["symbol"].astype(str).str.upper()
    df["date"] = df["date"].astype(str)
    df = df.sort_values(["symbol", "date"], kind="mergesort")
    out: dict[str, dict[str, float]] = {}
    for sym, grp in df.groupby("symbol", sort=False):
        tail = grp.tail(30)
        h = tail["high"].to_numpy(dtype=np.float64)
        lo = tail["low"].to_numpy(dtype=np.float64)
        c = tail["close"].to_numpy(dtype=np.float64)
        if len(c) < 2:
            continue
        prev_c = np.roll(c, 1)
        prev_c[0] = c[0]
        tr = np.maximum(h - lo, np.maximum(np.abs(h - prev_c), np.abs(lo - prev_c)))
        valid = tr[np.isfinite(tr)]
        if len(valid) == 0:
            continue
        window = valid[-14:]
        atr = float(np.mean(window))
        last_c = float(c[-1])
        if math.isfinite(atr) and atr > 0 and math.isfinite(last_c) and last_c > 0:
            out[str(sym)] = {
                "atr_14": round(atr, 2),
                "atr_pct": round(atr / last_c, 5),
                "prev_close": round(last_c, 2),
            }
    return out


def build_trade_plan(
    entry_price: float,
    strategy: str = "bsjp_idx_09",
    *,
    atr_14: float | None = None,
    capital_idr: float = 3_000_000.0,
    buy_fee: float = DEFAULT_BUY_FEE,
    sell_fee: float = DEFAULT_SELL_FEE,
) -> dict[str, Any]:
    """Build BEI tick-aligned Entry At / BEP / Stop Loss / TP1 / TP2 / R:R plan."""
    if not math.isfinite(entry_price) or entry_price <= 0:
        raise ValueError(f"Invalid entry_price: {entry_price!r}")

    entry = round_to_tick(entry_price, mode="nearest")
    tk = tick_size(entry)
    arb, ara = ara_arb_bounds(entry)
    sl_mult, sl_min_pct, sl_max_pct, tp1_r, tp2_r, label = STRATEGY_TEMPLATES.get(
        strategy, DEFAULT_TEMPLATE
    )

    if atr_14 is not None and math.isfinite(atr_14) and atr_14 > 0:
        raw_sl_dist = float(atr_14) * sl_mult
        atr_basis = f"ATR-14 ({atr_14:.1f} IDR) x {sl_mult:.1f}"
    else:
        raw_sl_dist = entry * ((sl_min_pct + sl_max_pct) / 2.0)
        atr_basis = f"Default pct {(sl_min_pct + sl_max_pct) * 50:.1f}%"

    sl_dist = min(max(raw_sl_dist, entry * sl_min_pct), entry * sl_max_pct)
    stop_loss = round_to_tick(max(arb, entry - sl_dist), mode="down")
    if stop_loss >= entry:
        stop_loss = round_to_tick(max(1.0, entry - tk), mode="down")

    # Round-trip break-even price accounting for buy commission and sell commission/tax.
    bep_raw = entry * (1.0 + buy_fee) / max(1e-6, 1.0 - sell_fee)
    bep_price = round_to_tick(bep_raw, mode="up")

    risk_per_share = max(float(tk), entry - stop_loss)
    tp1_raw = min(ara, entry + risk_per_share * tp1_r)
    tp2_raw = min(ara, entry + risk_per_share * tp2_r)
    tp1 = round_to_tick(tp1_raw, mode="up")
    if tp1 <= bep_price and bep_price + tk <= ara:
        tp1 = round_to_tick(bep_price + tk, mode="up")
    tp1 = min(tp1, ara)
    tp2 = round_to_tick(max(tp2_raw, tp1 + tk), mode="up")
    tp2 = min(tp2, ara)

    # Example sizing on one lot-rounded slot using provided capital_idr.
    lot_cost = entry * LOT_SIZE * (1.0 + buy_fee)
    max_lots = int(capital_idr // lot_cost) if lot_cost > 0 else 0
    shares = max_lots * LOT_SIZE
    cost_idr = shares * entry * (1.0 + buy_fee)

    def _net_pnl(exit_px: float) -> float:
        return shares * exit_px * (1.0 - sell_fee) - cost_idr

    net_sl_pct = (stop_loss * (1.0 - sell_fee) / (entry * (1.0 + buy_fee))) - 1.0
    net_tp1_pct = (tp1 * (1.0 - sell_fee) / (entry * (1.0 + buy_fee))) - 1.0
    net_tp2_pct = (tp2 * (1.0 - sell_fee) / (entry * (1.0 + buy_fee))) - 1.0
    risk_unit = abs(net_sl_pct) if net_sl_pct < 0 else 1e-6

    return {
        "strategy_label": label,
        "entry_at": entry,
        "bep_price": bep_price,
        "stop_loss": stop_loss,
        "tp1": tp1,
        "tp2": tp2,
        "arb_price": arb,
        "ara_price": ara,
        "tick_size": tk,
        "atr_14": None if atr_14 is None or not math.isfinite(atr_14) else round(float(atr_14), 2),
        "atr_basis": atr_basis,
        "sl_pct": round((stop_loss / entry - 1.0) * 100.0, 2),
        "tp1_pct": round((tp1 / entry - 1.0) * 100.0, 2),
        "tp2_pct": round((tp2 / entry - 1.0) * 100.0, 2),
        "net_sl_pct": round(net_sl_pct * 100.0, 2),
        "net_tp1_pct": round(net_tp1_pct * 100.0, 2),
        "net_tp2_pct": round(net_tp2_pct * 100.0, 2),
        "rr_net_tp1": round(net_tp1_pct / risk_unit, 2) if net_tp1_pct > 0 else 0.0,
        "rr_net_tp2": round(net_tp2_pct / risk_unit, 2) if net_tp2_pct > 0 else 0.0,
        "ref_capital_idr": round(capital_idr),
        "max_lots": max_lots,
        "slot_cost_idr": round(cost_idr),
        "risk_idr": round(_net_pnl(stop_loss)),
        "reward_tp1_idr": round(_net_pnl(tp1)),
        "reward_tp2_idr": round(_net_pnl(tp2)),
        "basis_status": "ASSUMED_TEMPLATE_FROM_VERIFIED_ATR",
    }
