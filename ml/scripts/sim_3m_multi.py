"""Strict OOS multi-stock Rp 3,000,000/day BEI 1-lot simulator across all 225 symbols."""

from __future__ import annotations

import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sim_3m_portfolio import BUY_FEE, DEFAULT_CAPITAL, SELL_FEE, calc_lot_order

from hajarkanan_ml.bsjp_bpjs_features import build_bpjs_panel, build_bsjp_panel
from hajarkanan_ml.bsjp_bpjs_train import _fit_pred_3
from hajarkanan_ml.v4_onnx import score_v4_onnx


def _alloc_multi_stock(
    cands: list[dict[str, Any]],
    capital: float,
    *,
    max_k: int | None,
    min_edge: float | None,
    buy_fee: float,
    fill_leftover: bool = True,
) -> tuple[list[dict[str, Any]], int, int, int]:
    """Allocate capital across many stocks (equal slot, whole lots, optional leftover top-up)."""
    pool = sorted(cands, key=lambda x: float(x["edge"]), reverse=True)
    if min_edge is not None:
        pool = [c for c in pool if float(c["edge"]) >= min_edge]
    if max_k is not None:
        pool = pool[:max_k]
    if not pool:
        return [], 0, round(capital), 0

    # Keep only stocks where at least 1 lot fits total capital, then equal-split across affordable pool.
    affordable = [c for c in pool if float(c["price"]) * 100.0 * (1.0 + buy_fee) <= capital]
    if not affordable:
        return [], 0, round(capital), len(pool)

    # Iteratively shrink slot count only if equal split cannot afford even 1 lot of the cheapest picked stock.
    slot = capital / len(affordable)
    orders: list[dict[str, Any]] = []
    skipped = len(pool) - len(affordable)
    used = 0
    for c in affordable:
        o = calc_lot_order(str(c["symbol"]), float(c["price"]), slot, buy_fee=buy_fee)
        if o["lots"] == 0:
            skipped += 1
            continue
        orders.append({**o, "edge": float(c["edge"]), "p_up": float(c["p_up"]), "p_dn": float(c["p_dn"]), "gross_ret": float(c.get("gross_ret", 0.0))})
        used += o["total_cost_idr"]

    leftover = capital - used
    if fill_leftover and orders:
        # Top-up 1 extra lot at a time to highest-edge stocks while cash remains.
        for o in orders:
            lot_cost = o["price"] * 100.0 * (1.0 + buy_fee)
            while leftover >= lot_cost:
                o["lots"] += 1
                o["shares"] = o["lots"] * 100
                o["gross_idr"] = round(o["shares"] * o["price"])
                o["buy_fee_idr"] = round(o["gross_idr"] * buy_fee)
                delta = o["gross_idr"] + o["buy_fee_idr"] - o["total_cost_idr"]
                o["total_cost_idr"] += delta
                used += delta
                leftover -= delta
                if max_k is None or len(orders) > 5:
                    # Spread leftover broadly instead of piling into #1 only.
                    break
    return orders, round(used), round(capital - used), skipped


def _sim_month_multi(
    df: pd.DataFrame,
    ret_col: str,
    price_col: str,
    *,
    capital: float,
    max_k: int | None,
    min_edge: float | None,
    rolling: bool,
    extra_slip: float = 0.0,
) -> dict[str, Any]:
    bf = BUY_FEE + extra_slip
    sf = SELL_FEE + extra_slip
    sub = df[df["exec_ok"] & np.isfinite(df[ret_col]) & np.isfinite(df["edge"]) & np.isfinite(df[price_col])].copy()
    by_day: dict[str, list[dict[str, Any]]] = {}
    for _, r in sub.iterrows():
        by_day.setdefault(str(r["date"]), []).append(
            {
                "symbol": str(r["symbol"]),
                "price": float(r[price_col]),
                "edge": float(r["edge"]),
                "p_up": float(r["p_up"]),
                "p_dn": float(r["p_dn"]),
                "gross_ret": float(r[ret_col]),
            }
        )

    equity = float(capital)
    tot_trades = 0
    tot_wins = 0
    tot_pnl = 0
    tot_skip = 0
    emiten_seen: set[str] = set()
    daily_counts: list[int] = []
    daily_log: list[dict[str, Any]] = []
    peak = equity
    max_dd = 0.0

    for day in sorted(by_day.keys()):
        day_budget = equity if rolling else float(capital)
        orders, used, leftover, skipped = _alloc_multi_stock(
            by_day[day], day_budget, max_k=max_k, min_edge=min_edge, buy_fee=bf
        )
        tot_skip += skipped
        day_pnl = 0
        proceeds_sum = 0.0
        for o in orders:
            sell_gross = o["gross_idr"] * (1.0 + o["gross_ret"])
            sell_fee = sell_gross * sf
            proc = sell_gross - sell_fee
            pnl = round(proc - o["total_cost_idr"])
            o["net_pnl_idr"] = pnl
            o["net_ret"] = round(pnl / o["total_cost_idr"], 5)
            day_pnl += pnl
            proceeds_sum += proc
            tot_trades += 1
            emiten_seen.add(o["symbol"])
            if pnl > 0:
                tot_wins += 1
        tot_pnl += day_pnl
        if rolling:
            equity = float(leftover) + proceeds_sum
            peak = max(peak, equity)
            max_dd = min(max_dd, equity / peak - 1.0)
        daily_counts.append(len(orders))
        daily_log.append(
            {
                "date": day,
                "n_emiten": len(orders),
                "used_idr": used,
                "leftover_idr": leftover,
                "pnl_idr": day_pnl,
                "end_equity_idr": round(equity if rolling else (capital + tot_pnl)),
                "top_syms": [f"{o['symbol']}({o['lots']}l)" for o in orders[:8]],
            }
        )

    final_eq = round(equity) if rolling else round(capital + tot_pnl)
    avg_k = round(sum(daily_counts) / max(1, len(daily_counts)), 1)
    return {
        "max_k": max_k,
        "min_edge": min_edge,
        "avg_emiten_day": avg_k,
        "unique_emiten": len(emiten_seen),
        "days_active": sum(1 for c in daily_counts if c > 0),
        "trades_filled": tot_trades,
        "win_rate_pct": round((tot_wins / tot_trades) * 100.0, 1) if tot_trades else None,
        "skipped_slots": tot_skip,
        "end_equity_idr": final_eq,
        "total_pnl_idr": tot_pnl,
        "return_pct": round((final_eq / capital - 1.0) * 100.0, 2),
        "max_dd_pct": round(max_dd * 100.0, 2),
        "daily_log": daily_log,
    }


def _score_nov_oos(panel: pd.DataFrame, feat_cols: list[str], ret_col: str, up_thr: float, dn_thr: float) -> pd.DataFrame:
    df = panel.sort_values(["date", "symbol"]).reset_index(drop=True)
    ret = df[ret_col].to_numpy(dtype=np.float32)
    dates = df["date"].to_numpy()
    fca_ok = (~df["is_fca_causal"].to_numpy(dtype=bool)) if "is_fca_causal" in df.columns else np.ones(len(df), dtype=bool)
    # Strict purge: exclude any bar whose next-day target leaks into November 2026.
    uniq_tr = np.sort(np.unique(dates[dates < "2026-11-01"]))
    max_tr_d = str(uniq_tr[-3])
    tr_i = np.flatnonzero((dates <= max_tr_d) & np.isfinite(ret) & fca_ok)
    te_i = np.flatnonzero((dates >= "2026-11-01") & (dates < "2026-12-01"))
    X = df[feat_cols].to_numpy(dtype=np.float32)
    y_up = np.where(np.isfinite(ret), (ret >= up_thr).astype(np.int8), 0)
    y_dn = np.where(np.isfinite(ret), (ret <= dn_thr).astype(np.int8), 0)
    pu = _fit_pred_3(X[tr_i], y_up[tr_i], X[te_i])
    pdn = _fit_pred_3(X[tr_i], y_dn[tr_i], X[te_i])
    out = df.iloc[te_i].copy()
    out["p_up"] = pu
    out["p_dn"] = pdn
    out["edge"] = pu - 0.8 * pdn
    return out


def _score_live_all(strat: str, panel: pd.DataFrame, models_dir: Path, by_sr: dict[tuple[str, str], list[dict[str, Any]]], pcol: str) -> list[dict[str, Any]]:
    lday = str(panel["date"].max())
    lat = panel[panel["date"] == lday].copy().reset_index(drop=True)
    cols = by_sr[(strat, "up")][0]["feature_names"]
    X_lat = lat[cols].to_numpy(dtype=np.float32)
    pu = np.mean([score_v4_onnx(m, models_dir, X_lat) for m in by_sr[(strat, "up")]], axis=0)
    pdn = np.mean([score_v4_onnx(m, models_dir, X_lat) for m in by_sr[(strat, "dn")]], axis=0)
    lat["p_up"] = np.round(pu, 4)
    lat["p_dn"] = np.round(pdn, 4)
    lat["edge"] = np.round(pu - 0.8 * pdn, 4)
    ok = lat[lat["exec_ok"]].sort_values("edge", ascending=False)
    return [
        {"symbol": str(r["symbol"]), "price": float(r[pcol]), "p_up": float(r["p_up"]), "p_dn": float(r["p_dn"]), "edge": float(r["edge"])}
        for _, r in ok.iterrows()
    ]


def main() -> int:
    t0 = time.time()
    data_dir = Path("../data")
    cur, models_dir, export_dir = data_dir / "curated", data_dir / "models", data_dir / "export"
    bars_1h = pd.read_parquet(cur / "bars_1h.parquet")
    bars_daily = pd.read_parquet(cur / "bars_daily.parquet")
    indices_1d = pd.read_parquet(cur / "indices_1d.parquet")
    sectors = pd.read_parquet(cur / "fundamentals_tv.parquet")[["symbol", "sector"]]

    manifest = json.loads((models_dir / "bsjp_bpjs_clean_manifest.json").read_text(encoding="utf-8"))
    by_sr: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for m in manifest["models"]:
        by_sr.setdefault((str(m["strategy"]), str(m["role"])), []).append(m)

    bsjp_df, bsjp_cols = build_bsjp_panel(bars_1h, bars_daily, indices_1d, sectors, min_date="2023-01-01")
    bpjs_df, bpjs_cols = build_bpjs_panel(bars_1h, bars_daily, indices_1d, sectors, min_date="2023-01-01")

    specs = [
        ("bsjp_idx_09", bsjp_df, bsjp_cols, "bsjp_idx_ret_09", 0.015, -0.015, "bsjp_entry_px"),
        ("bsjp_idx_c2c", bsjp_df, bsjp_cols, "bsjp_idx_ret_c2c", 0.025, -0.025, "bsjp_entry_px"),
        ("bpjs_clean_16", bpjs_df, bpjs_cols, "bpjs_ret_16", 0.020, -0.020, "bpjs_entry_px"),
    ]
    grids = [
        ("k1", 1, None),
        ("k3", 3, None),
        ("k5", 5, None),
        ("k10", 10, None),
        ("k15", 15, None),
        ("k20", 20, None),
        ("k30", 30, None),
        ("all_e05", None, 0.05),
        ("all_e10", None, 0.10),
        ("all_pos", None, 0.00),
    ]

    results: dict[str, Any] = {}
    live_multi: dict[str, Any] = {}
    for name, panel, fc, rcol, ut, dt, pcol in specs:
        print(f"\n=== STRICT OOS NOV 2026 ALL-225: {name.upper()} ===", flush=True)
        nov = _score_nov_oos(panel, fc, rcol, ut, dt)
        s_res: dict[str, Any] = {}
        for gname, mk, me in grids:
            r4 = _sim_month_multi(nov, rcol, pcol, capital=DEFAULT_CAPITAL, max_k=mk, min_edge=me, rolling=True, extra_slip=0.0)
            r6 = _sim_month_multi(nov, rcol, pcol, capital=DEFAULT_CAPITAL, max_k=mk, min_edge=me, rolling=True, extra_slip=0.001)
            f4 = _sim_month_multi(nov, rcol, pcol, capital=DEFAULT_CAPITAL, max_k=mk, min_edge=me, rolling=False, extra_slip=0.0)
            s_res[gname] = {
                "rolling_04": {k: v for k, v in r4.items() if k != "daily_log"},
                "rolling_06": {k: v for k, v in r6.items() if k != "daily_log"},
                "flat_04_pnl": f4["total_pnl_idr"],
                "daily_log_04": r4["daily_log"] if gname in ("k10", "k15", "k20", "all_e05") else [],
            }
            print(
                f"  {gname:8s} | avg_k={r4['avg_emiten_day']:4.1f} uniq={r4['unique_emiten']:3d} tr={r4['trades_filled']:4d} "
                f"WR={r4['win_rate_pct']}% DD={r4['max_dd_pct']:+.2f}% | "
                f"Roll04: Rp {r4['end_equity_idr']:,} ({r4['return_pct']:+.2f}%) | "
                f"Roll06: Rp {r6['end_equity_idr']:,} ({r6['return_pct']:+.2f}%) | skip={r4['skipped_slots']}",
                flush=True,
            )
        results[name] = s_res

        live_all = _score_live_all(name, panel, models_dir, by_sr, pcol)
        live_multi[name] = {}
        for lk, mk, me in [("k10", 10, None), ("k15", 15, None), ("k20", 20, None), ("all_e05", None, 0.05)]:
            ords, used, left, skip = _alloc_multi_stock(live_all, DEFAULT_CAPITAL, max_k=mk, min_edge=me, buy_fee=BUY_FEE)
            live_multi[name][lk] = {"n_emiten": len(ords), "used_idr": used, "leftover_idr": left, "skipped": skip, "orders": ords}
        l15 = live_multi[name]["k15"]
        print(f"  LIVE 2026-12-21 K=15: n={l15['n_emiten']} used=Rp {l15['used_idr']:,} left=Rp {l15['leftover_idr']:,} skip={l15['skipped']} -> {[(o['symbol'], o['lots']) for o in l15['orders']]}", flush=True)

    out = {
        "updated_at": datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "capital_idr": DEFAULT_CAPITAL,
        "period": "2026-11-02 -> 2026-11-30 (strict OOS train<=2026-10-28, FCA excluded)",
        "results": results,
        "live_2026_12_21": live_multi,
    }
    out_p = export_dir / "sim_3m_multi.json"
    out_p.write_text(json.dumps(out, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(f"\nWROTE {out_p} in {time.time() - t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
