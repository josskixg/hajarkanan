"""Exact BEI 1-lot (100 shares) Rp 3,000,000/day BSJP & BPJS portfolio simulator."""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

LOT_SIZE = 100
BUY_FEE = 0.0015
SELL_FEE = 0.0025
DEFAULT_CAPITAL = 3_000_000


def calc_lot_order(symbol: str, price: float, budget_idr: float, *, buy_fee: float = BUY_FEE) -> dict[str, Any]:
    """Compute realistic BEI whole-lot order within budget_idr (incl. buy fee)."""
    if not math.isfinite(price) or price <= 0 or budget_idr <= 0:
        return {"symbol": symbol, "price": price, "lots": 0, "shares": 0, "gross_idr": 0, "buy_fee_idr": 0, "total_cost_idr": 0, "leftover_idr": round(max(0.0, budget_idr)), "skipped": "invalid_price"}
    one_lot_gross = price * LOT_SIZE
    one_lot_total = one_lot_gross * (1.0 + buy_fee)
    lots = math.floor(budget_idr / one_lot_total)
    if lots <= 0:
        return {
            "symbol": symbol,
            "price": round(float(price), 2),
            "lots": 0,
            "shares": 0,
            "gross_idr": 0,
            "buy_fee_idr": 0,
            "total_cost_idr": 0,
            "leftover_idr": round(budget_idr),
            "skipped": f"1_lot_rp_{round(one_lot_total)}_gt_budget",
        }
    gross = round(lots * one_lot_gross)
    fee = round(gross * buy_fee)
    total = gross + fee
    return {
        "symbol": symbol,
        "price": round(float(price), 2),
        "lots": lots,
        "shares": lots * LOT_SIZE,
        "gross_idr": gross,
        "buy_fee_idr": fee,
        "total_cost_idr": total,
        "leftover_idr": round(budget_idr - total),
        "skipped": None,
    }


def _run_nov_plan(
    rows: list[dict[str, Any]],
    *,
    capital: float,
    max_slots: int,
    min_edge: float | None,
    rolling: bool,
    extra_slip_each_way: float = 0.0,
) -> dict[str, Any]:
    by_day: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_day.setdefault(str(r["date"]), []).append(r)

    bf = BUY_FEE + extra_slip_each_way
    sf = SELL_FEE + extra_slip_each_way
    equity = float(capital)
    daily_log: list[dict[str, Any]] = []
    tot_trades = 0
    tot_wins = 0
    tot_pnl = 0
    skipped_slots = 0

    for day in sorted(by_day.keys()):
        cands = sorted(by_day[day], key=lambda x: float(x["edge"]), reverse=True)
        if min_edge is not None:
            cands = [c for c in cands if float(c["edge"]) >= min_edge]
        picked = cands[:max_slots]
        day_budget = equity if rolling else float(capital)
        if not picked:
            daily_log.append({"date": day, "orders": [], "used_idr": 0, "leftover_idr": round(day_budget), "pnl_idr": 0, "end_equity_idr": round(equity)})
            continue

        slot_budget = day_budget / len(picked)
        orders = []
        used = 0
        day_pnl = 0
        for p in picked:
            ord_info = calc_lot_order(str(p["symbol"]), float(p["price"]), slot_budget, buy_fee=bf)
            if ord_info["lots"] == 0:
                skipped_slots += 1
                orders.append({**ord_info, "gross_ret": float(p["gross_ret"]), "net_pnl_idr": 0, "net_ret": 0.0})
                continue
            g_ret = float(p["gross_ret"])
            sell_gross = ord_info["gross_idr"] * (1.0 + g_ret)
            sell_fee = sell_gross * sf
            proceeds = sell_gross - sell_fee
            pnl = round(proceeds - ord_info["total_cost_idr"])
            used += ord_info["total_cost_idr"]
            day_pnl += pnl
            tot_trades += 1
            if pnl > 0:
                tot_wins += 1
            orders.append(
                {
                    **ord_info,
                    "sell_fee_idr": round(sell_fee),
                    "proceeds_idr": round(proceeds),
                    "gross_ret": round(g_ret, 5),
                    "net_ret": round(pnl / ord_info["total_cost_idr"], 5),
                    "net_pnl_idr": pnl,
                }
            )
        leftover = round(day_budget - used)
        tot_pnl += day_pnl
        if rolling:
            equity = float(leftover) + sum(o.get("proceeds_idr", 0) for o in orders)
        daily_log.append(
            {
                "date": day,
                "orders": orders,
                "used_idr": used,
                "leftover_idr": leftover,
                "pnl_idr": day_pnl,
                "end_equity_idr": round(equity if rolling else (capital + tot_pnl)),
            }
        )

    final_eq = round(equity) if rolling else round(capital + tot_pnl)
    return {
        "mode": "rolling" if rolling else "flat_daily",
        "start_capital_idr": int(capital),
        "end_equity_idr": final_eq,
        "total_pnl_idr": int(tot_pnl),
        "return_pct": round((final_eq / capital - 1.0) * 100.0, 2),
        "days_total": len(by_day),
        "days_active": sum(1 for d in daily_log if any(o["lots"] > 0 for o in d["orders"])),
        "trades_filled": tot_trades,
        "trades_won": tot_wins,
        "win_rate_pct": round((tot_wins / tot_trades) * 100.0, 1) if tot_trades else None,
        "skipped_slots": skipped_slots,
        "fee_rt_pct": round((bf + sf) * 100.0, 2),
        "daily_log": daily_log,
    }


def _live_alloc(picks: list[dict[str, Any]], capital: float, max_slots: int, label: str, actionable_only: bool = False, min_edge: float = 0.0) -> dict[str, Any]:
    pool = [p for p in picks if (float(p["edge"]) >= min_edge if actionable_only else True)][:max_slots]
    if not pool:
        return {"label": label, "budget_idr": int(capital), "slot_budget_idr": 0, "orders": [], "used_idr": 0, "leftover_idr": int(capital)}
    slot = capital / len(pool)
    orders = [calc_lot_order(str(p["symbol"]), float(p["ref_price"]), slot) | {"edge": float(p["edge"]), "p_up": float(p["p_up"]), "p_dn": float(p["p_dn"]), "ref_val_b": round(float(p["ref_value_idr"]) / 1e9, 2)} for p in pool]
    used = sum(o["total_cost_idr"] for o in orders)
    return {
        "label": label,
        "budget_idr": int(capital),
        "slot_budget_idr": round(slot),
        "orders": orders,
        "used_idr": used,
        "leftover_idr": round(capital - used),
    }


def main() -> int:
    export_dir = Path("../data/export")
    nov = json.loads((export_dir / "bsjp_bpjs_clean_nov2026.json").read_text(encoding="utf-8"))["trades_top3_daily"]
    lat = json.loads((export_dir / "bsjp_bpjs_clean_latest.json").read_text(encoding="utf-8"))["picks"]

    plans_spec = [
        ("bsjp_idx_c2c_top1", "bsjp_idx_c2c", 1, None, DEFAULT_CAPITAL, "BSJP C2C Top-1 (Rp 3jt)"),
        ("bsjp_idx_09_top3_all", "bsjp_idx_09", 3, None, DEFAULT_CAPITAL, "BSJP 09 Top-3 All Days (Rp 1jt/slot)"),
        ("bsjp_idx_09_e020", "bsjp_idx_09", 3, 0.20, DEFAULT_CAPITAL, "BSJP 09 edge>=0.20 (maks 3)"),
        ("bpjs_clean_16_top3_all", "bpjs_clean_16", 3, None, DEFAULT_CAPITAL, "BPJS 16 Top-3 All Days (Rp 1jt/slot)"),
        ("bpjs_clean_16_e025", "bpjs_clean_16", 3, 0.25, DEFAULT_CAPITAL, "BPJS 16 edge>=0.25 (maks 3)"),
        ("split_bsjp09_1.5m", "bsjp_idx_09", 2, None, DEFAULT_CAPITAL / 2.0, "Split T+2: BSJP 09 Rp 1.5jt (Top-2)"),
        ("split_bpjs16_1.5m", "bpjs_clean_16", 2, None, DEFAULT_CAPITAL / 2.0, "Split T+2: BPJS 16 Rp 1.5jt (Top-2)"),
    ]

    plans: dict[str, Any] = {}
    for key, src, k, me, cap, title in plans_spec:
        plans[key] = {
            "title": title,
            "source": src,
            "max_slots": k,
            "min_edge": me,
            "rolling_04": _run_nov_plan(nov[src], capital=cap, max_slots=k, min_edge=me, rolling=True, extra_slip_each_way=0.0),
            "flat_04": _run_nov_plan(nov[src], capital=cap, max_slots=k, min_edge=me, rolling=False, extra_slip_each_way=0.0),
            "rolling_06": _run_nov_plan(nov[src], capital=cap, max_slots=k, min_edge=me, rolling=True, extra_slip_each_way=0.001),
        }
        r4, f4, r6 = plans[key]["rolling_04"], plans[key]["flat_04"], plans[key]["rolling_06"]
        print(
            f"{key:24s} | tr={r4['trades_filled']:2d} ({r4['days_active']:2d}d) WR={r4['win_rate_pct']}% | "
            f"Roll04: Rp {r4['end_equity_idr']:,} ({r4['return_pct']:+.2f}%) | "
            f"Flat04 PnL: Rp {f4['total_pnl_idr']:+,} | "
            f"Roll06: Rp {r6['end_equity_idr']:,} ({r6['return_pct']:+.2f}%) | skip={r4['skipped_slots']}"
        )

    live_allocations = {
        "bsjp_c2c_actionable": _live_alloc(lat["bsjp_idx_c2c"], DEFAULT_CAPITAL, 1, "BSJP C2C Actionable (Top-1, Rp 3jt)", actionable_only=True, min_edge=0.0),
        "bsjp_09_watchlist_3m": _live_alloc(lat["bsjp_idx_09"], DEFAULT_CAPITAL, 3, "BSJP 09 Simulasi Top-3 (Watchlist, Rp 1jt/slot)", actionable_only=False),
        "bpjs_16_watchlist_3m": _live_alloc(lat["bpjs_clean_16"], DEFAULT_CAPITAL, 3, "BPJS 16 Simulasi Top-3 (Watchlist, Rp 1jt/slot)", actionable_only=False),
        "split_1.5m_each": {
            "bsjp_09": _live_alloc(lat["bsjp_idx_09"], DEFAULT_CAPITAL / 2.0, 2, "Split BSJP 09 (Rp 1.5jt, Top-2)"),
            "bpjs_16": _live_alloc(lat["bpjs_clean_16"], DEFAULT_CAPITAL / 2.0, 2, "Split BPJS 16 (Rp 1.5jt, Top-2)"),
        },
    }
    print("\n=== LIVE ALLOCATION (2026-12-21, Rp 3,000,000, 1 lot = 100 lembar, 225 emiten) ===")
    for k in ("bsjp_c2c_actionable", "bsjp_09_watchlist_3m", "bpjs_16_watchlist_3m"):
        a = live_allocations[k]
        print(f"  [{a['label']}] used=Rp {a['used_idr']:,} leftover=Rp {a['leftover_idr']:,}")
        for o in a["orders"]:
            print(f"    - {o['symbol']:5s} px={o['price']:6.0f} lots={o['lots']:3d} ({o['shares']:5d} lbr) cost=Rp {o['total_cost_idr']:,} fee=Rp {o['buy_fee_idr']:,} edge={o['edge']:+.4f} skip={o['skipped']}")

    out = {
        "updated_at": datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "capital_idr": DEFAULT_CAPITAL,
        "lot_size": LOT_SIZE,
        "buy_fee": BUY_FEE,
        "sell_fee": SELL_FEE,
        "universe_symbols": 225,
        "period": "2026-11-02 -> 2026-11-30",
        "plans": plans,
        "live_allocations": live_allocations,
        "t2_note": "Akun reguler BEI menerapkan settlement T+2: gunakan split Rp 1.5jt BSJP + Rp 1.5jt BPJS (atau fasilitas trading limit) agar tidak gagal bayar.",
    }
    out_p = export_dir / "sim_3m_daily.json"
    out_p.write_text(json.dumps(out, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print("WROTE:", out_p)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
