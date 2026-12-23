"""Assemble static data.json and candles.json for GitHub Pages (v0.1.0)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from hajarkanan_ml.trade_plan import build_trade_plan, compute_atr14_map

APP_VERSION = "0.1.0"
DAILY_BAR_LIMIT = 80
HOURLY_BAR_LIMIT = 84
# Offset UTC->WIB (+7h) so TradingView Lightweight Charts displays WIB clock labels.
WIB_OFFSET_SEC = 7 * 3600


def _load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _collect_symbols(lat: dict[str, Any], multi: dict[str, Any]) -> list[str]:
    syms: set[str] = set()
    for rows in (lat.get("picks") or {}).values():
        for r in rows or []:
            if r.get("symbol"):
                syms.add(str(r["symbol"]).upper())
    for strat_grid in (multi.get("live_2026_12_21") or {}).values():
        for bucket in (strat_grid or {}).values():
            for o in (bucket or {}).get("orders") or []:
                if o.get("symbol"):
                    syms.add(str(o["symbol"]).upper())
    return sorted(syms)


def _export_candles(cur_dir: Path, symbols: list[str]) -> tuple[dict[str, Any], dict[str, dict[str, float]]]:
    bd_path = cur_dir / "bars_daily.parquet"
    b1h_path = cur_dir / "bars_1h.parquet"
    if not symbols or not bd_path.exists():
        return {}, {}

    sym_set = set(symbols)
    bd = pd.read_parquet(bd_path, columns=["symbol", "date", "open", "high", "low", "close", "volume"])
    bd["symbol"] = bd["symbol"].astype(str).str.upper()
    bd = bd[bd["symbol"].isin(sym_set)].copy()
    bd["date"] = bd["date"].astype(str)
    bd = bd.sort_values(["symbol", "date"], kind="mergesort")
    atr_map = compute_atr14_map(bd)
    bd_max = str(bd["date"].max()) if not bd.empty else ""

    b1h = pd.DataFrame()
    if b1h_path.exists():
        b1h = pd.read_parquet(b1h_path, columns=["symbol", "ts_utc", "date", "open", "high", "low", "close", "volume"])
        b1h["symbol"] = b1h["symbol"].astype(str).str.upper()
        b1h = b1h[b1h["symbol"].isin(sym_set)].copy()
        b1h["date"] = b1h["date"].astype(str)
        b1h = b1h.sort_values(["symbol", "ts_utc"], kind="mergesort")

    out: dict[str, Any] = {}
    for sym in symbols:
        d_rows = bd[bd["symbol"] == sym].tail(DAILY_BAR_LIMIT)
        d_list = [
            {
                "t": str(r.date),
                "o": round(float(r.open), 2),
                "h": round(float(r.high), 2),
                "l": round(float(r.low), 2),
                "c": round(float(r.close), 2),
                "v": round(float(r.volume), 0),
            }
            for r in d_rows.itertuples(index=False)
        ]

        h_list: list[dict[str, Any]] = []
        if not b1h.empty:
            h_sym = b1h[b1h["symbol"] == sym]
            # Append trailing daily bars aggregated from 1H when bars_daily lags behind.
            if bd_max:
                lag = h_sym[h_sym["date"] > bd_max]
                if not lag.empty:
                    agg = (
                        lag.groupby("date", sort=True)
                        .agg(open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"), volume=("volume", "sum"))
                        .reset_index()
                    )
                    for r in agg.itertuples(index=False):
                        d_list.append(
                            {
                                "t": str(r.date),
                                "o": round(float(r.open), 2),
                                "h": round(float(r.high), 2),
                                "l": round(float(r.low), 2),
                                "c": round(float(r.close), 2),
                                "v": round(float(r.volume), 0),
                                "src": "agg_1h",
                            }
                        )
            h_tail = h_sym.tail(HOURLY_BAR_LIMIT)
            h_list = [
                {
                    "t": int(r.ts_utc) + WIB_OFFSET_SEC,
                    "o": round(float(r.open), 2),
                    "h": round(float(r.high), 2),
                    "l": round(float(r.low), 2),
                    "c": round(float(r.close), 2),
                    "v": round(float(r.volume), 0),
                }
                for r in h_tail.itertuples(index=False)
            ]
        out[sym] = {"1d": d_list[-DAILY_BAR_LIMIT:], "1h": h_list}
    return out, atr_map


def _enrich_picks_with_plans(
    picks: dict[str, list[dict[str, Any]]],
    atr_map: dict[str, dict[str, float]],
) -> dict[str, list[dict[str, Any]]]:
    enriched: dict[str, list[dict[str, Any]]] = {}
    for strat, rows in picks.items():
        new_rows: list[dict[str, Any]] = []
        for r in rows or []:
            sym = str(r.get("symbol", "")).upper()
            px = float(r.get("ref_price", 0.0))
            tplan = r.get("trade_plan")
            if not tplan and px > 0:
                atr_val = (atr_map.get(sym) or {}).get("atr_14")
                tplan = build_trade_plan(px, strat, atr_14=atr_val, capital_idr=3_000_000.0)
            new_rows.append({**r, "trade_plan": tplan})
        enriched[strat] = new_rows
    return enriched


def _enrich_multi_live(
    multi_live: dict[str, Any],
    atr_map: dict[str, dict[str, float]],
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for strat, grid in (multi_live or {}).items():
        s_out: dict[str, Any] = {}
        for gk, bucket in (grid or {}).items():
            orders = []
            for o in (bucket or {}).get("orders") or []:
                sym = str(o.get("symbol", "")).upper()
                px = float(o.get("price", 0.0))
                slot_cap = float(o.get("total_cost_idr") or 300_000.0)
                tp = None
                if px > 0:
                    atr_val = (atr_map.get(sym) or {}).get("atr_14")
                    tp = build_trade_plan(px, strat, atr_14=atr_val, capital_idr=slot_cap)
                orders.append(
                    {
                        **o,
                        "entry_at": tp["entry_at"] if tp else px,
                        "stop_loss": tp["stop_loss"] if tp else None,
                        "tp1": tp["tp1"] if tp else None,
                        "tp2": tp["tp2"] if tp else None,
                        "rr_net_tp1": tp["rr_net_tp1"] if tp else None,
                    }
                )
            s_out[gk] = {**(bucket or {}), "orders": orders}
        out[strat] = s_out
    return out


def build_pages_data(export_dir: Path, pages_dir: Path, cur_dir: Path | None = None) -> tuple[Path, Path]:
    pages_dir.mkdir(parents=True, exist_ok=True)
    rep = _load_json(export_dir / "bsjp_bpjs_clean_report.json")
    lat = _load_json(export_dir / "bsjp_bpjs_clean_latest.json")
    led = _load_json(export_dir / "bsjp_bpjs_ledger.json")
    sim = _load_json(export_dir / "sim_3m_daily.json")
    multi = _load_json(export_dir / "sim_3m_multi.json")

    cur_resolved = cur_dir if cur_dir is not None else export_dir.parent / "curated"
    symbols = _collect_symbols(lat, multi)
    candles_map, atr_map = _export_candles(cur_resolved, symbols)

    compact_strats: dict[str, Any] = {}
    for k, v in (rep.get("strategies") or {}).items():
        compact_strats[k] = {
            "ret_col": v.get("ret_col"),
            "oof_date_min": v.get("oof_date_min"),
            "oof_date_max": v.get("oof_date_max"),
            "classification": v.get("classification"),
            "random_baseline": v.get("random_baseline"),
            "daily_eval": v.get("daily_eval"),
            "monthly_2026": v.get("monthly_2026"),
        }

    compact_plans: dict[str, Any] = {}
    for pk, pv in (sim.get("plans") or {}).items():
        compact_plans[pk] = {
            "title": pv["title"],
            "source": pv["source"],
            "max_slots": pv["max_slots"],
            "min_edge": pv["min_edge"],
            "rolling_04": pv["rolling_04"],
            "flat_04": {k: v for k, v in pv["flat_04"].items() if k != "daily_log"},
            "rolling_06": {k: v for k, v in pv["rolling_06"].items() if k != "daily_log"},
        }

    compact_multi: dict[str, Any] = {}
    for st, grid in (multi.get("results") or {}).items():
        compact_multi[st] = {
            gk: {
                "rolling_04": gv["rolling_04"],
                "rolling_06": gv["rolling_06"],
                "flat_04_pnl": gv["flat_04_pnl"],
                **({"daily_log_04": gv["daily_log_04"]} if gv.get("daily_log_04") else {}),
            }
            for gk, gv in grid.items()
        }

    payload = {
        "version": APP_VERSION,
        "generated_at": datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "fca_filtered": bool(lat.get("fca_filtered", True)),
        "bars_daily_max": lat.get("bars_daily_max"),
        "meta": lat.get("meta") or {},
        "picks": _enrich_picks_with_plans(lat.get("picks") or {}, atr_map),
        "atr_map": atr_map,
        "strategies": compact_strats,
        "ledger": {
            "summary": led.get("summary") or {},
            "entries": (led.get("entries") or [])[-100:],
        },
        "sim_3m": {
            "capital_idr": sim.get("capital_idr", 3_000_000),
            "period": sim.get("period", ""),
            "t2_note": sim.get("t2_note", ""),
            "live_allocations": sim.get("live_allocations") or {},
            "plans": compact_plans,
        },
        "sim_3m_multi": {
            "period": multi.get("period", ""),
            "results": compact_multi,
            "live_2026_12_21": _enrich_multi_live(multi.get("live_2026_12_21") or {}, atr_map),
        },
    }

    data_p = pages_dir / "data.json"
    data_p.write_text(json.dumps(payload, separators=(",", ":"), allow_nan=False) + "\n", encoding="utf-8")

    candles_p = pages_dir / "candles.json"
    candles_payload = {
        "version": APP_VERSION,
        "bars_daily_max": lat.get("bars_daily_max"),
        "symbol_count": len(candles_map),
        "symbols": candles_map,
    }
    candles_p.write_text(json.dumps(candles_payload, separators=(",", ":"), allow_nan=False) + "\n", encoding="utf-8")
    return data_p, candles_p


def main() -> int:
    export_dir = Path("../data/export")
    pages_dir = Path("../pages")
    data_p, candles_p = build_pages_data(export_dir, pages_dir)
    print(f"WROTE {data_p} ({data_p.stat().st_size / 1024:.1f} KB)")
    print(f"WROTE {candles_p} ({candles_p.stat().st_size / 1024:.1f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
