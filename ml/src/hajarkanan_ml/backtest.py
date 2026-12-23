"""Realistic BEI / IDX portfolio backtester.

Simulates periodic top-K long-only rebalancing using:
- IDX 5-tier tick size rounding on execution prices
- Lot size = 100 shares (integer lots only)
- Buy fee = 0.15%, Sell fee = 0.25% (configurable)
- Suspension filtering (no fills on volume == 0 / suspended bars)
- Locked ARA block on buys and locked ARB block on sells
- Corporate-action adjusted return basis (adjusting fill price by adj_close/close ratio)
- Equal-weight liquid universe benchmark curve
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from hajarkanan_ml.idx_rules import (
    DEFAULT_AUTO_REJECT,
    DEFAULT_BUY_FEE,
    DEFAULT_SELL_FEE,
    LOT_SIZE,
    AutoRejectConfig,
    calc_buy_cost,
    calc_sell_proceeds,
    is_at_ara,
    is_at_arb,
    round_lots,
    round_to_tick,
)


@dataclass(frozen=True)
class BacktestConfig:
    initial_capital_idr: float = 100_000_000.0
    top_k: int = 5
    rebalance_every_days: int = 5
    buy_fee: float = DEFAULT_BUY_FEE
    sell_fee: float = DEFAULT_SELL_FEE
    lot_size: int = LOT_SIZE
    auto_reject: AutoRejectConfig = DEFAULT_AUTO_REJECT
    filter_ara_arb: bool = True
    score_direction: str = "higher_better"
    slippage_bps: float = 0.0
    max_participation_pct: float = 0.0


def _compute_metrics(
    equity_curve: list[dict[str, Any]],
    trade_pnls: list[float],
    trades_count: int,
) -> dict[str, Any]:
    if len(equity_curve) < 2:
        return {
            "total_return": 0.0,
            "cagr": 0.0,
            "sharpe": 0.0,
            "max_drawdown": 0.0,
            "win_rate": 0.0,
            "profit_factor": 0.0,
            "trades": int(trades_count),
        }

    eq = np.array([p["equity"] for p in equity_curve], dtype=float)
    total_return = float(eq[-1] / eq[0] - 1.0) if eq[0] > 0 else 0.0

    n_days = len(eq) - 1
    years = max(n_days / 252.0, 1e-6)
    cagr = float((eq[-1] / eq[0]) ** (1.0 / years) - 1.0) if eq[0] > 0 and eq[-1] > 0 else -1.0

    rets = np.diff(eq) / np.where(eq[:-1] > 0, eq[:-1], np.nan)
    rets = rets[np.isfinite(rets)]
    if len(rets) >= 2 and np.std(rets, ddof=1) > 1e-12:
        sharpe = float(np.mean(rets) / np.std(rets, ddof=1) * math.sqrt(252.0))
    else:
        sharpe = 0.0

    peaks = np.maximum.accumulate(eq)
    drawdowns = (eq - peaks) / np.where(peaks > 0, peaks, np.nan)
    max_dd = float(np.nanmin(drawdowns)) if len(drawdowns) else 0.0

    if trade_pnls:
        wins = [p for p in trade_pnls if p > 0]
        losses = [abs(p) for p in trade_pnls if p < 0]
        win_rate = float(len(wins) / len(trade_pnls))
        if losses:
            profit_factor = float(sum(wins) / sum(losses)) if wins else 0.0
        else:
            profit_factor = float(len(wins)) if wins else 0.0
    else:
        win_rate = 0.0
        profit_factor = 0.0

    return {
        "total_return": round(total_return, 6),
        "cagr": round(cagr, 6),
        "sharpe": round(sharpe, 4),
        "max_drawdown": round(max_dd, 6),
        "win_rate": round(win_rate, 4),
        "profit_factor": round(profit_factor, 4),
        "trades": int(trades_count),
    }


def run_backtest(
    df: pd.DataFrame,
    score_col: str = "score",
    cfg: BacktestConfig = BacktestConfig(),
) -> dict[str, Any]:
    """Run daily-marked, periodic-rebalanced BEI backtest over signal dataframe.

    Required columns: `date`, `symbol`, `close`, `adj_close`, `volume`, `is_suspended`,
    `in_liquid_universe`, and `score_col`. Optional: `high`, `low`, `prev_close`.
    """
    if df.empty or score_col not in df.columns:
        return {**_compute_metrics([], [], 0), "equity_curve": [], "skipped_ara": 0, "skipped_arb": 0, "skipped_suspended": 0}

    work = df.sort_values(["symbol", "date"]).copy()
    if "prev_close" not in work.columns:
        work["prev_close"] = work.groupby("symbol")["close"].shift(1)
    if "high" not in work.columns:
        work["high"] = work["close"]
    if "low" not in work.columns:
        work["low"] = work["close"]

    # Track adjustment multiplier so splits/dividends stay neutral in portfolio valuation.
    work["adj_factor"] = np.where(
        work["close"].astype(float) > 0,
        work["adj_close"].astype(float) / work["close"].astype(float),
        1.0,
    )
    work = work.sort_values(["date", "symbol"]).reset_index(drop=True)
    dates = sorted(work["date"].astype(str).unique().tolist())

    if len(dates) < 2:
        return {**_compute_metrics([], [], 0), "equity_curve": [], "skipped_ara": 0, "skipped_arb": 0, "skipped_suspended": 0}

    by_date: dict[str, dict[str, dict[str, Any]]] = {}
    for d, g in work.groupby("date", sort=False):
        by_date[str(d)] = {str(r["symbol"]): r for r in g.to_dict(orient="records")}

    cash = float(cfg.initial_capital_idr)
    # symbol -> {shares, entry_adj_price, entry_cost_idr}
    positions: dict[str, dict[str, float]] = {}
    last_adj_price: dict[str, float] = {}

    benchmark = 1.0
    prev_liq_adj: dict[str, float] = {}

    equity_curve: list[dict[str, Any]] = []
    trade_pnls: list[float] = []
    trades_count = 0
    skipped_ara = 0
    skipped_arb = 0
    skipped_suspended = 0

    ascending = cfg.score_direction == "lower_better"
    slip_rate = max(0.0, cfg.slippage_bps) / 10_000.0

    # Rebalance decisions computed from day t-1 signals, executed at day t close (no lookahead).
    for day_idx, d in enumerate(dates):
        today = by_date[d]

        # Update benchmark return from previous liquid universe.
        if prev_liq_adj:
            b_rets = []
            for sym, prev_p in prev_liq_adj.items():
                row = today.get(sym)
                if row is not None and prev_p > 0:
                    curr_p = float(row["adj_close"])
                    if math.isfinite(curr_p) and curr_p > 0:
                        b_rets.append(curr_p / prev_p - 1.0)
            if b_rets:
                benchmark *= 1.0 + float(np.mean(b_rets))

        # Update latest known marks.
        for sym, row in today.items():
            adj_p = float(row["adj_close"])
            if math.isfinite(adj_p) and adj_p > 0:
                last_adj_price[sym] = adj_p

        # Rebalance on day t using signal generated on day t-1.
        if day_idx > 0 and ((day_idx - 1) % cfg.rebalance_every_days == 0):
            prev_day = by_date[dates[day_idx - 1]]
            candidates = []
            for sym, row in prev_day.items():
                if not bool(row.get("in_liquid_universe", False)):
                    continue
                sc = row.get(score_col)
                if sc is None or not math.isfinite(float(sc)):
                    continue
                candidates.append((sym, float(sc)))
            candidates.sort(key=lambda item: item[1], reverse=not ascending)
            desired = [sym for sym, _ in candidates[: cfg.top_k]]
            desired_set = set(desired)

            # 1) Sell positions not in desired set.
            for sym in list(positions.keys()):
                if sym in desired_set:
                    continue
                row = today.get(sym)
                if row is None or bool(row.get("is_suspended", False)) or float(row.get("volume", 0.0) or 0.0) <= 0:
                    skipped_suspended += 1
                    continue
                raw_close = float(row["close"])
                prev_c = row.get("prev_close")
                high = row.get("high")
                if (
                    cfg.filter_ara_arb
                    and prev_c is not None
                    and math.isfinite(float(prev_c))
                    and float(prev_c) > 0
                    and is_at_arb(raw_close, float(prev_c), float(high) if high is not None else None, cfg.auto_reject, locked_only=True)
                ):
                    skipped_arb += 1
                    continue

                fill_raw = round_to_tick(raw_close * (1.0 - slip_rate), mode="down")
                adj_factor = float(row.get("adj_factor", 1.0) or 1.0)
                fill_adj = fill_raw * adj_factor

                pos = positions.pop(sym)
                shares = int(pos["shares"])
                proceeds = calc_sell_proceeds(fill_adj, shares, cfg.sell_fee)
                cash += proceeds
                trade_pnls.append(proceeds - pos["entry_cost_idr"])
                trades_count += 1

            # 2) Compute current total equity before opening new positions.
            held_value = sum(pos["shares"] * last_adj_price.get(sym, 0.0) for sym, pos in positions.items())
            total_eq = cash + held_value
            target_per_slot = total_eq / max(1, cfg.top_k)

            # 3) Buy missing desired symbols respecting lots, cash, fees, slippage, participation, suspensions, ARA.
            for sym in desired:
                if sym in positions:
                    continue
                row = today.get(sym)
                if row is None or bool(row.get("is_suspended", False)) or float(row.get("volume", 0.0) or 0.0) <= 0:
                    skipped_suspended += 1
                    continue
                raw_close = float(row["close"])
                prev_c = row.get("prev_close")
                low = row.get("low")
                if (
                    cfg.filter_ara_arb
                    and prev_c is not None
                    and math.isfinite(float(prev_c))
                    and float(prev_c) > 0
                    and is_at_ara(raw_close, float(prev_c), float(low) if low is not None else None, cfg.auto_reject, locked_only=True)
                ):
                    skipped_ara += 1
                    continue

                fill_raw = round_to_tick(raw_close * (1.0 + slip_rate), mode="up")
                adj_factor = float(row.get("adj_factor", 1.0) or 1.0)
                fill_adj = fill_raw * adj_factor
                if fill_adj <= 0:
                    continue

                budget = min(target_per_slot, cash)
                if cfg.max_participation_pct > 0:
                    day_val = float(row.get("value_idr", 0.0) or 0.0)
                    if day_val <= 0:
                        day_val = raw_close * float(row.get("volume", 0.0) or 0.0)
                    budget = min(budget, day_val * cfg.max_participation_pct)
                unit_cost = fill_adj * (1.0 + cfg.buy_fee)
                shares = round_lots(budget / unit_cost, cfg.lot_size)
                if shares <= 0:
                    continue
                cost = calc_buy_cost(fill_adj, shares, cfg.buy_fee)
                if cost > cash:
                    shares = round_lots(cash / unit_cost, cfg.lot_size)
                    cost = calc_buy_cost(fill_adj, shares, cfg.buy_fee)
                if shares <= 0 or cost > cash:
                    continue

                cash -= cost
                positions[sym] = {
                    "shares": float(shares),
                    "entry_adj_price": fill_adj,
                    "entry_cost_idr": cost,
                }
                trades_count += 1

        # End-of-day mark-to-market.
        port_value = cash + sum(pos["shares"] * last_adj_price.get(sym, 0.0) for sym, pos in positions.items())
        norm_eq = port_value / cfg.initial_capital_idr if cfg.initial_capital_idr > 0 else 1.0
        equity_curve.append(
            {
                "date": d,
                "equity": round(norm_eq, 6),
                "benchmark": round(benchmark, 6),
            }
        )

        # Snapshot today's liquid universe adj prices for next day's benchmark step.
        prev_liq_adj = {
            sym: float(row["adj_close"])
            for sym, row in today.items()
            if bool(row.get("in_liquid_universe", False)) and math.isfinite(float(row["adj_close"])) and float(row["adj_close"]) > 0
        }

    # Close out open positions statistically for trade PnL summary? Keep them marked, only count realized trades.
    metrics = _compute_metrics(equity_curve, trade_pnls, trades_count)
    return {
        **metrics,
        "equity_curve": equity_curve,
        "skipped_ara": skipped_ara,
        "skipped_arb": skipped_arb,
        "skipped_suspended": skipped_suspended,
    }
