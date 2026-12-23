"""Train, backtest (OOF + Oct/Nov/Dec 2026), and export BSJP & BPJS ONNX daily strategies."""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from hajarkanan_ml.bsjp_bpjs_features import build_bpjs_panel, build_bsjp_panel
from hajarkanan_ml.bsjp_bpjs_train import FEE_ONLY, FEE_SLIP, run_strategy_suite


def _extract_nov_trades(oof: pd.DataFrame, ret_col: str, pcol: str, top_k: int = 3) -> list[dict[str, Any]]:
    sub = oof[oof["date"].str.startswith("2026-11") & oof["exec_ok"] & np.isfinite(oof[ret_col])].copy()
    if sub.empty:
        return []
    picks = sub.sort_values(["date", "edge"], ascending=[True, False]).groupby("date", sort=True).head(top_k)
    return [
        {
            "date": str(r["date"]),
            "symbol": str(r["symbol"]),
            "price": round(float(r[pcol]), 2),
            "p_up": round(float(r["p_up"]), 4),
            "p_dn": round(float(r["p_dn"]), 4),
            "edge": round(float(r["edge"]), 4),
            "gross_ret": round(float(r[ret_col]), 5),
            "net_04": round(float(r[ret_col]) - FEE_ONLY, 5),
            "net_06": round(float(r[ret_col]) - FEE_SLIP, 5),
            "ihsg_up_prev": None if pd.isna(r.get("ihsg_up_prev")) else float(r["ihsg_up_prev"]),
        }
        for _, r in picks.iterrows()
    ]


def main() -> int:
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="", help="Comma-separated strategy names: bsjp_09,bsjp_10,bpjs_16")
    args = ap.parse_args()
    wanted = {s.strip() for s in args.only.split(",") if s.strip()}

    t0 = time.time()
    data_dir = Path("../data")
    cur = data_dir / "curated"
    models_dir = data_dir / "models"
    export_dir = data_dir / "export"
    cache_dir = export_dir / "bsjp_bpjs_clean_runs"
    cache_dir.mkdir(parents=True, exist_ok=True)

    bars_1h = pd.read_parquet(cur / "bars_1h.parquet")
    bars_daily = pd.read_parquet(cur / "bars_daily.parquet")
    indices_1d = pd.read_parquet(cur / "indices_1d.parquet")
    sectors = pd.read_parquet(cur / "fundamentals_tv.parquet")[["symbol", "sector"]]

    need_bsjp = not wanted or bool(wanted & {"bsjp_idx_09", "bsjp_idx_c2c"})
    need_bpjs = not wanted or "bpjs_clean_16" in wanted
    print("Building clean FCA-filtered BSJP & BPJS panels...", flush=True)
    bsjp_df, bsjp_cols = build_bsjp_panel(bars_1h, bars_daily, indices_1d, sectors, min_date="2023-01-01") if need_bsjp else (pd.DataFrame(), [])
    bpjs_df, bpjs_cols = build_bpjs_panel(bars_1h, bars_daily, indices_1d, sectors, min_date="2023-01-01") if need_bpjs else (pd.DataFrame(), [])
    if need_bsjp:
        print(f"BSJP shape={bsjp_df.shape} feats={len(bsjp_cols)} fca_rows={int(bsjp_df['is_fca_causal'].sum())}", flush=True)
    if need_bpjs:
        print(f"BPJS shape={bpjs_df.shape} feats={len(bpjs_cols)} fca_rows={int(bpjs_df['is_fca_causal'].sum())}", flush=True)

    configs = [
        ("bsjp_idx_09", bsjp_df, bsjp_cols, "bsjp_idx_ret_09", 0.015, -0.015, "bsjp_entry_px"),
        ("bsjp_idx_c2c", bsjp_df, bsjp_cols, "bsjp_idx_ret_c2c", 0.025, -0.025, "bsjp_entry_px"),
        ("bpjs_clean_16", bpjs_df, bpjs_cols, "bpjs_ret_16", 0.020, -0.020, "bpjs_entry_px"),
    ]
    for name, df, fc, rcol, up_t, dn_t, pcol in configs:
        if wanted and name not in wanted:
            continue
        ts = time.time()
        print(f"\n=== RUN {name.upper()} ({rcol}, up>={up_t:.1%}, dn<={dn_t:.1%}, FCA excluded) ===", flush=True)
        rep, man, oof, live = run_strategy_suite(
            name,
            df,
            fc,
            bars_1h,
            ret_col=rcol,
            up_thr=up_t,
            dn_thr=dn_t,
            models_dir=models_dir,
            exclude_fca_train=True,
            export=True,
        )
        nov_trades = _extract_nov_trades(oof, rcol, pcol, top_k=3)
        c = rep["classification"]
        print(f"  AUC up={c['up_auc']} (PR {c['up_pr']}, base {c['up_base']}) | dn={c['dn_auc']} (PR {c['dn_pr']})", flush=True)
        print(f"  RAND: {rep['random_baseline']}", flush=True)
        for k in ("top1_all_days", "top2_all_days", "top3_all_days", "top3_edge_010", "top3_edge_020", "top3_edge_025"):
            print(f"  {k:15s}: {rep['daily_eval'][k]}", flush=True)
        for mo in ("2026-10", "2026-11", "2026-12"):
            print(f"  {mo} top3_all: {rep['monthly_2026'].get(mo, {}).get('top3_all')}", flush=True)
        print(f"  TOP3 LIVE ({rep['live_date']}): {live[:3]}", flush=True)
        print(f"  Elapsed {name}: {time.time() - ts:.1f}s", flush=True)
        (cache_dir / f"{name}.json").write_text(
            json.dumps({"report": rep, "manifest": man, "live": live, "nov_trades": nov_trades}, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )

    reports, manifest_all, live_all, nov_all = {}, [], {}, {}
    for name in ("bsjp_idx_09", "bsjp_idx_c2c", "bpjs_clean_16"):
        cp = cache_dir / f"{name}.json"
        if not cp.exists():
            continue
        blob = json.loads(cp.read_text(encoding="utf-8"))
        reports[name] = blob["report"]
        manifest_all.extend(blob["manifest"])
        live_all[name] = blob["live"]
        nov_all[name] = blob["nov_trades"]
    if len(reports) == 3:
        now = datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        (export_dir / "bsjp_bpjs_clean_report.json").write_text(
            json.dumps({"updated_at": now, "fee_only": FEE_ONLY, "fee_slip": FEE_SLIP, "fca_filtered": True, "strategies": reports}, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )
        (export_dir / "bsjp_bpjs_clean_latest.json").write_text(
            json.dumps({"updated_at": now, "fca_filtered": True, "picks": live_all}, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )
        (export_dir / "bsjp_bpjs_clean_nov2026.json").write_text(
            json.dumps({"updated_at": now, "fca_filtered": True, "trades_top3_daily": nov_all}, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )
        (models_dir / "bsjp_bpjs_clean_manifest.json").write_text(
            json.dumps({"schema_version": 2, "updated_at": now, "fca_filtered": True, "models": manifest_all}, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )
    print(f"\nDONE ({args.only or 'all'}) in {time.time() - t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
