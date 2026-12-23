"""Fast daily ONNX inference & shadow-ledger updater for clean BSJP/BPJS strategies."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from hajarkanan_ml.bsjp_bpjs_features import build_bpjs_panel, build_bsjp_panel
from hajarkanan_ml.paper_track import load_ledger, save_ledger
from hajarkanan_ml.trade_plan import build_trade_plan, compute_atr14_map
from hajarkanan_ml.v4_onnx import score_v4_onnx

STRATEGY_RULES: dict[str, dict[str, Any]] = {
    "bsjp_idx_09": {"top_k": 3, "min_edge": 0.20, "label": "BSJP 16:00->09:00"},
    "bsjp_idx_c2c": {"top_k": 1, "min_edge": 0.00, "label": "BSJP 16:00->16:00"},
    "bpjs_clean_16": {"top_k": 3, "min_edge": 0.25, "label": "BPJS 10:00->16:00"},
}


def _score_strategy(
    strat: str,
    panel: pd.DataFrame,
    models_dir: Path,
    by_strat_role: dict[tuple[str, str], list[dict[str, Any]]],
    atr_map: dict[str, dict[str, float]] | None = None,
    max_picks: int = 0,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str, int]:
    """Score latest date via ONNX ensemble and return (ranked_picks, actionable_picks, date, fca_blocked_n).

    max_picks=0 exports all eligible non-FCA candidates (no artificial top-10 cap).
    """
    lat_day = str(panel["date"].max())
    lat = panel[panel["date"] == lat_day].copy().reset_index(drop=True)
    up_models = by_strat_role.get((strat, "up"), [])
    dn_models = by_strat_role.get((strat, "dn"), [])
    if not up_models or not dn_models or lat.empty:
        return [], [], lat_day, 0

    cols = up_models[0]["feature_names"]
    X_lat = lat[cols].to_numpy(dtype=np.float32)
    p_up = np.mean([score_v4_onnx(m, models_dir, X_lat) for m in up_models], axis=0)
    p_dn = np.mean([score_v4_onnx(m, models_dir, X_lat) for m in dn_models], axis=0)
    lat["p_up"] = np.round(p_up, 4)
    lat["p_dn"] = np.round(p_dn, 4)
    lat["edge"] = np.round(lat["p_up"] - 0.8 * lat["p_dn"], 4)

    fca_blocked = int(lat["is_fca_causal"].sum()) if "is_fca_causal" in lat.columns else 0
    pcol = "close_15" if strat.startswith("bsjp") else "c09"
    vcol = "val_15" if strat.startswith("bsjp") else "val09"
    clean = lat[lat["exec_ok"]].sort_values("edge", ascending=False)
    rule = STRATEGY_RULES[strat]
    amap = atr_map or {}

    def _to_rec(r: pd.Series) -> dict[str, Any]:
        sym = str(r["symbol"])
        px = round(float(r[pcol]), 2)
        atr_val = (amap.get(sym.upper()) or {}).get("atr_14")
        tplan = build_trade_plan(px, strat, atr_14=atr_val, capital_idr=3_000_000.0)
        return {
            "symbol": sym,
            "date": str(r["date"]),
            "ref_price": px,
            "ref_value_idr": round(float(r[vcol]), 0),
            "p_up": float(r["p_up"]),
            "p_dn": float(r["p_dn"]),
            "edge": float(r["edge"]),
            "is_fca_causal": bool(r.get("is_fca_causal", False)),
            "ihsg_up_prev": None if pd.isna(r.get("ihsg_up_prev")) else float(r["ihsg_up_prev"]),
            "trade_plan": tplan,
        }

    ranked_df = clean.head(int(max_picks)) if max_picks and max_picks > 0 else clean
    ranked = [_to_rec(r) for _, r in ranked_df.iterrows()]
    act_df = clean[clean["edge"] >= float(rule["min_edge"])].head(int(rule["top_k"]))
    actionable = [_to_rec(r) for _, r in act_df.iterrows()]
    return ranked, actionable, lat_day, fca_blocked


def _append_bsjp_bpjs_ledger(ledger_path: Path, strat: str, picks: list[dict[str, Any]], fee_rt: float) -> int:
    entries = load_ledger(ledger_path)
    seen = {(e["timeframe"], e["symbol"], e["signal_ts"]) for e in entries}
    now = datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    added = 0
    for p in picks:
        key = (strat, p["symbol"], p["date"])
        if key in seen:
            continue
        entries.append(
            {
                "id": f"{strat}_{p['symbol']}_{p['date']}",
                "timeframe": strat,
                "symbol": p["symbol"],
                "signal_ts": p["date"],
                "signal_price": p["ref_price"],
                "horizon_bars": 1,
                "p_brk": p["p_up"],
                "p_crash": p["p_dn"],
                "edge": p["edge"],
                "ihsg_trend_up": p["ihsg_up_prev"],
                "signal_label": STRATEGY_RULES[strat]["label"],
                "fee_rt": fee_rt,
                "status": "open",
                "recorded_at": now,
                "entry_ts": None,
                "entry_price": None,
                "exit_ts": None,
                "exit_price": None,
                "gross_ret": None,
                "net_ret": None,
            }
        )
        seen.add(key)
        added += 1
    save_ledger(ledger_path, entries)
    return added


def main() -> int:
    ap = argparse.ArgumentParser(description="Score clean BSJP/BPJS ONNX models and update daily shadow ledger.")
    ap.add_argument("--data-dir", default="../data")
    ap.add_argument("--fee-rt", type=float, default=0.004)
    ap.add_argument("--ledger-path", default="")
    ap.add_argument("--latest-path", default="")
    ap.add_argument("--max-picks", type=int, default=0, help="0 = export all eligible candidates (default), >0 = cap per strategy")
    args = ap.parse_args()

    data_dir = Path(args.data_dir)
    cur = data_dir / "curated"
    models_dir = data_dir / "models"
    export_dir = data_dir / "export"
    ledger_path = Path(args.ledger_path) if args.ledger_path else export_dir / "bsjp_bpjs_ledger.json"
    latest_path = Path(args.latest_path) if args.latest_path else export_dir / "bsjp_bpjs_clean_latest.json"

    manifest = json.loads((models_dir / "bsjp_bpjs_clean_manifest.json").read_text(encoding="utf-8"))
    by_sr: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for m in manifest["models"]:
        by_sr.setdefault((str(m["strategy"]), str(m["role"])), []).append(m)

    bars_1h = pd.read_parquet(cur / "bars_1h.parquet")
    bars_daily = pd.read_parquet(cur / "bars_daily.parquet")
    indices_1d = pd.read_parquet(cur / "indices_1d.parquet")
    sectors = pd.read_parquet(cur / "fundamentals_tv.parquet")[["symbol", "sector"]]

    atr_map = compute_atr14_map(bars_daily)

    # 90-day warmup covers rolling 20d volume/IDX/FCA features cleanly.
    cutoff = str(sorted(bars_1h["date"].astype(str).unique())[max(0, bars_1h["date"].nunique() - 90)])
    b1h_sub = bars_1h[bars_1h["date"].astype(str) >= cutoff].copy()
    bsjp_df, _ = build_bsjp_panel(b1h_sub, bars_daily, indices_1d, sectors, min_date=cutoff)
    bpjs_df, _ = build_bpjs_panel(b1h_sub, bars_daily, indices_1d, sectors, min_date=cutoff)

    picks_out: dict[str, list[dict[str, Any]]] = {}
    meta_out: dict[str, Any] = {}
    for strat, panel in [("bsjp_idx_09", bsjp_df), ("bsjp_idx_c2c", bsjp_df), ("bpjs_clean_16", bpjs_df)]:
        ranked, act, lday, fca_n = _score_strategy(strat, panel, models_dir, by_sr, atr_map=atr_map, max_picks=args.max_picks)
        added = _append_bsjp_bpjs_ledger(ledger_path, strat, act, args.fee_rt)
        picks_out[strat] = ranked
        meta_out[strat] = {"live_date": lday, "fca_blocked": fca_n, "candidates": len(ranked), "actionable": len(act), "recorded_new": added}
        print(f"[{strat:13s}] date={lday} fca_blocked={fca_n:2d} candidates={len(ranked):3d} actionable={len(act)} recorded_new={added} top3={[(x['symbol'], x['edge']) for x in ranked[:3]]}")

    now = datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    latest_path.write_text(
        json.dumps({"updated_at": now, "fca_filtered": True, "bars_daily_max": str(bars_daily["date"].max()), "meta": meta_out, "picks": picks_out}, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    print("UPDATED:", latest_path, "|", ledger_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
