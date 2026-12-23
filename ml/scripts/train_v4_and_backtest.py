"""Strict out-of-sample monthly 30-day shadow backtest + v4 ensemble ONNX export."""

from __future__ import annotations

import argparse
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import average_precision_score, roc_auc_score
from xgboost import XGBClassifier

from hajarkanan_ml.paper_track import (
    ROUND_TRIP_COST,
    filter_actionable_signals,
    load_ledger,
    record_signals,
    settle_open_trades,
    summarize_ledger,
)
from hajarkanan_ml.v4_features import build_v4_1h_panel
from hajarkanan_ml.v4_onnx import export_v4_model_onnx, score_v4_onnx

HORIZON = 8
BRK_THR = 0.03


def _fit_predict_ensemble(
    X_tr: np.ndarray,
    y_tr: np.ndarray,
    X_te: np.ndarray,
) -> dict[str, np.ndarray]:
    """Fit HGB + LGBM + XGB single-thread and return probability predictions."""
    hgb = HistGradientBoostingClassifier(
        max_iter=200, max_depth=5, learning_rate=0.04, min_samples_leaf=60, l2_regularization=3.0, random_state=42
    ).fit(X_tr, y_tr)
    ph = hgb.predict_proba(X_te)[:, 1].astype(np.float64)

    med = np.nanmedian(X_tr, axis=0)
    med = np.where(np.isfinite(med), med, 0.0).astype(np.float32)
    Xtr_i = np.where(np.isfinite(X_tr), X_tr, med[None, :]).astype(np.float32)
    Xte_i = np.where(np.isfinite(X_te), X_te, med[None, :]).astype(np.float32)

    lgb = LGBMClassifier(
        n_estimators=220, num_leaves=31, min_child_samples=80, learning_rate=0.04,
        subsample=0.8, subsample_freq=1, colsample_bytree=0.8, reg_lambda=3.0,
        n_jobs=1, verbose=-1, random_state=42,
    ).fit(Xtr_i, y_tr)
    pl = lgb.predict_proba(Xte_i)[:, 1].astype(np.float64)

    xgb = XGBClassifier(
        n_estimators=220, max_depth=5, learning_rate=0.04, subsample=0.8, colsample_bytree=0.8,
        min_child_weight=60, reg_lambda=3.0, tree_method="hist", eval_metric="logloss",
        n_jobs=1, random_state=42,
    ).fit(Xtr_i, y_tr)
    px = xgb.predict_proba(Xte_i)[:, 1].astype(np.float64)
    return {"hgb": ph, "lgb": pl, "xgb": px}


def _simulate_month_ledger(
    te_df: pd.DataFrame,
    bars_1h_sub: pd.DataFrame,
    p_brk: np.ndarray,
    p_crash: np.ndarray,
    *,
    month_tag: str,
    thr: float,
    max_per_day: int,
    stop_loss: float | None,
    ledger_path: Path,
) -> dict[str, Any]:
    """Run causal day-by-day shadow ledger using Track C paper_track engine."""
    if ledger_path.exists():
        ledger_path.unlink()
    work = te_df[["symbol", "dt_wib", "date", "close", "value_idr", "ara_lock", "ihsg_up_prev"]].copy()
    work["p_brk"] = p_brk
    work["p_crash"] = p_crash
    work["edge_score"] = p_brk - 0.7 * p_crash
    work["ihsg_trend_up"] = work["ihsg_up_prev"]
    work["signal"] = np.where((work["p_brk"] >= thr) & (work["p_crash"] < 0.25), "high_conviction_buy", "neutral")

    raw_hc = int((work["signal"] == "high_conviction_buy").sum())
    existing: list[dict[str, Any]] = []
    for day in sorted(work["date"].unique()):
        day_rows = work[(work["date"] == day) & (work["signal"] == "high_conviction_buy")]
        if day_rows.empty:
            continue
        # Process chronologically per bar so earliest qualifying intraday bar wins.
        for _, grp in day_rows.groupby("dt_wib", sort=True):
            sigs = grp.to_dict(orient="records")
            picked = filter_actionable_signals(
                sigs,
                max_per_day=max_per_day,
                min_price=100.0,
                min_value_idr=5e8,
                block_ara=True,
                require_ihsg_up=False,
                existing_entries=existing,
                timeframe="1h",
            )
            if picked:
                record_signals(
                    ledger_path,
                    picked,
                    timeframe="1h",
                    horizon_bars=HORIZON,
                    max_per_day=max_per_day,
                    stop_loss_pct=stop_loss,
                    take_profit_pct=None,
                )
                existing = load_ledger(ledger_path)

    if ledger_path.exists():
        settle_open_trades(ledger_path, bars_1h_sub, timeframe="1h")
        entries = load_ledger(ledger_path)
    else:
        entries = []
    summary = summarize_ledger(entries, min_closed=10, min_days=5, min_pf=2.0, min_ev=0.02, min_ci_lo=0.55)
    return {
        "month": month_tag,
        "thr": thr,
        "stop_loss": stop_loss,
        "raw_hc_bars": raw_hc,
        "summary": summary,
        "entries": entries,
    }


def _eval_month(
    panel: pd.DataFrame,
    bars_1h: pd.DataFrame,
    feat_cols: list[str],
    month: str,
    *,
    stride: int,
    tmp_dir: Path,
) -> dict[str, Any]:
    t0 = time.time()
    m_start = f"{month}-01"
    next_y, next_m = (int(month[:4]) + 1, 1) if month[5:7] == "12" else (int(month[:4]), int(month[5:7]) + 1)
    m_end = f"{next_y:04d}-{next_m:02d}-01"

    fwd = panel["fwd8"].to_numpy(dtype=np.float32)
    dates = panel["date"].to_numpy()
    te_mask = (dates >= m_start) & (dates < m_end)
    te_idx = np.flatnonzero(te_mask)
    if len(te_idx) == 0:
        return {"month": month, "error": "no rows"}

    # Strict purge: exclude any training bar whose actual label exit date enters test month.
    exit_dates = panel["exit_date"].to_numpy()
    uniq_tr_ts = np.sort(np.unique(panel.loc[dates < m_start, "ts_utc"].to_numpy()))
    if len(uniq_tr_ts) <= HORIZON + 5:
        return {"month": month, "error": "insufficient train history"}
    max_tr_ts = uniq_tr_ts[-(HORIZON + 5)]
    tr_mask = (
        (panel["ts_utc"].to_numpy() <= max_tr_ts)
        & (exit_dates < m_start)
        & np.isfinite(fwd)
    )
    tr_idx = np.flatnonzero(tr_mask)[:: max(1, stride)]

    X_all = panel[feat_cols].to_numpy(dtype=np.float32)
    y_brk = (fwd >= BRK_THR).astype(np.int8)
    y_crsh = (fwd <= -BRK_THR).astype(np.int8)

    pb_map = _fit_predict_ensemble(X_all[tr_idx], y_brk[tr_idx], X_all[te_idx])
    pc_map = _fit_predict_ensemble(X_all[tr_idx], y_crsh[tr_idx], X_all[te_idx])
    pb_avg = (pb_map["hgb"] + pb_map["lgb"] + pb_map["xgb"]) / 3.0
    pc_avg = (pc_map["hgb"] + pc_map["lgb"] + pc_map["xgb"]) / 3.0
    pb_cons = np.minimum.reduce([pb_map["hgb"], pb_map["lgb"], pb_map["xgb"]])
    pc_cons = np.maximum.reduce([pc_map["hgb"], pc_map["lgb"], pc_map["xgb"]])

    te_fin = np.isfinite(fwd[te_idx])
    aucs: dict[str, Any] = {}
    for label, pb, pc in [
        ("hgb", pb_map["hgb"], pc_map["hgb"]),
        ("lgb", pb_map["lgb"], pc_map["lgb"]),
        ("xgb", pb_map["xgb"], pc_map["xgb"]),
        ("ens_avg", pb_avg, pc_avg),
        ("ens_cons", pb_cons, pc_cons),
    ]:
        yb, yc = y_brk[te_idx][te_fin], y_crsh[te_idx][te_fin]
        aucs[label] = {
            "brk_auc": round(float(roc_auc_score(yb, pb[te_fin])), 4),
            "brk_pr": round(float(average_precision_score(yb, pb[te_fin])), 4),
            "crash_auc": round(float(roc_auc_score(yc, pc[te_fin])), 4),
            "crash_pr": round(float(average_precision_score(yc, pc[te_fin])), 4),
        }

    te_df = panel.iloc[te_idx].copy()
    liq = (~te_df["ara_lock"]) & (te_df["close"] >= 100.0) & (te_df["value_idr"] >= 5e8) & np.isfinite(te_df["fwd8"])
    rand_net = te_df.loc[liq, "fwd8"].to_numpy() - ROUND_TRIP_COST
    rand_base = {
        "n": len(rand_net),
        "wr_net": round(float(np.mean(rand_net > 0)), 4) if len(rand_net) else None,
        "ev_net": round(float(np.mean(rand_net)), 5) if len(rand_net) else None,
    }

    # Include 10 days after month-end in bar lookup so late-month trades settle causally.
    settle_end_m = f"{next_y:04d}-{next_m:02d}-15"
    b_sub = bars_1h[(bars_1h["date"] >= m_start) & (bars_1h["date"] <= settle_end_m)].copy()
    runs: dict[str, Any] = {}
    for mode, pb, pc in [("ens_cons", pb_cons, pc_cons), ("ens_avg", pb_avg, pc_avg)]:
        for thr in (0.65, 0.70, 0.75):
            for sl in (None, 0.08):
                key = f"{mode}_p{int(thr*100)}_{'nosl' if sl is None else 'sl8'}"
                lp = tmp_dir / f"bt_{month}_{key}.json"
                runs[key] = _simulate_month_ledger(
                    te_df, b_sub, pb, pc, month_tag=month, thr=thr, max_per_day=3, stop_loss=sl, ledger_path=lp
                )
    train_end_d = str(panel.iloc[tr_idx]["date"].max()) if len(tr_idx) else "?"
    print(
        f"[{month}] train_end={train_end_d} "
        f"test={te_df['date'].min()!s}->{te_df['date'].max()!s} ({len(te_idx)} rows) "
        f"ens_avg AUC={aucs['ens_avg']['brk_auc']}/{aucs['ens_avg']['crash_auc']} "
        f"rand_ev={rand_base['ev_net']} elapsed={time.time()-t0:.1f}s",
        flush=True,
    )
    return {
        "month": month,
        "test_min": str(te_df["date"].min()),
        "test_max": str(te_df["date"].max()),
        "train_max_ts": int(max_tr_ts),
        "train_rows": len(tr_idx),
        "test_rows": len(te_idx),
        "random_baseline": rand_base,
        "classification": aucs,
        "runs": runs,
        "elapsed_sec": round(time.time() - t0, 1),
    }


def _export_production(
    panel: pd.DataFrame,
    feat_cols: list[str],
    models_dir: Path,
    export_dir: Path,
    *,
    stride: int,
) -> dict[str, Any]:
    fwd = panel["fwd8"].to_numpy(dtype=np.float32)
    fit_idx = np.flatnonzero(np.isfinite(fwd))[:: max(1, stride)]
    X_all = panel[feat_cols].to_numpy(dtype=np.float32)
    latest_idx = panel.groupby("symbol", sort=False)["ts_utc"].idxmax()
    X_latest = panel.loc[latest_idx, feat_cols].to_numpy(dtype=np.float32)
    X_sample = X_latest[:25]

    manifest_models: list[dict[str, Any]] = []
    lat_probs: dict[str, dict[str, np.ndarray]] = {"brk": {}, "crash": {}}
    for role, y_arr in [("brk", (fwd >= BRK_THR).astype(np.int8)), ("crash", (fwd <= -BRK_THR).astype(np.int8))]:
        for kind in ("hgb", "lgb", "xgb"):
            mid = f"v4_1h_{role}_{kind}"
            meta = export_v4_model_onnx(
                model_id=mid,
                kind=kind,
                X_train=X_all[fit_idx],
                y_train=y_arr[fit_idx],
                X_sample_raw=X_sample,
                feat_cols=feat_cols,
                models_dir=models_dir,
            )
            manifest_models.append({"timeframe": "1h", "role": role, "horizon_bars": HORIZON, "brk_thr": BRK_THR, **meta})
            lat_probs[role][kind] = score_v4_onnx(meta, models_dir, X_latest)
            print(f"  EXPORTED {mid}.onnx ({meta['size_bytes']//1024} KB, parity={meta['parity_max_abs_diff']:.2e})", flush=True)

    pb_avg = (lat_probs["brk"]["hgb"] + lat_probs["brk"]["lgb"] + lat_probs["brk"]["xgb"]) / 3.0
    pc_avg = (lat_probs["crash"]["hgb"] + lat_probs["crash"]["lgb"] + lat_probs["crash"]["xgb"]) / 3.0
    pb_cons = np.minimum.reduce([lat_probs["brk"]["hgb"], lat_probs["brk"]["lgb"], lat_probs["brk"]["xgb"]])
    pc_cons = np.maximum.reduce([lat_probs["crash"]["hgb"], lat_probs["crash"]["lgb"], lat_probs["crash"]["xgb"]])

    lat = panel.loc[latest_idx, ["symbol", "dt_wib", "close", "value_idr", "ara_lock", "ihsg_up_prev"]].copy().reset_index(drop=True)
    lat["p_brk_avg"] = np.round(pb_avg, 4)
    lat["p_crash_avg"] = np.round(pc_avg, 4)
    lat["p_brk_cons"] = np.round(pb_cons, 4)
    lat["p_crash_cons"] = np.round(pc_cons, 4)
    lat["edge_cons"] = np.round(pb_cons - 0.7 * pc_cons, 4)
    lat["signal"] = np.where((pb_cons >= 0.70) & (pc_cons < 0.25) & (~lat["ara_lock"]), "high_conviction_buy", np.where(pc_cons >= 0.55, "crash_risk", "neutral"))

    now = datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    manifest = {
        "schema_version": 4,
        "updated_at": now,
        "feature_count": len(feat_cols),
        "feature_mode": "v4_1h_mtf_4h_1d_idx_flow_ext_ihsg_gate",
        "models": manifest_models,
    }
    (models_dir / "v4_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    sig_recs = lat.sort_values("edge_cons", ascending=False).to_dict(orient="records")
    (export_dir / "v4_signals_latest.json").write_text(
        json.dumps({"updated_at": now, "signals": sig_recs}, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    return {"manifest_models": len(manifest_models), "live_rows": len(sig_recs), "hc_buy": sum(1 for r in sig_recs if r["signal"] == "high_conviction_buy"), "top3": sig_recs[:3]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default="../data")
    ap.add_argument("--months", default="2026-10,2026-11,2026-12")
    ap.add_argument("--stride", type=int, default=3)
    ap.add_argument("--export-production", action="store_true")
    ap.add_argument("--tmp-dir", default="../data/export/bt_tmp")
    args = ap.parse_args()

    data_dir = Path(args.data_dir)
    cur = data_dir / "curated"
    tmp_dir = Path(args.tmp_dir)
    tmp_dir.mkdir(parents=True, exist_ok=True)

    bars_1h = pd.read_parquet(cur / "bars_1h.parquet")
    bars_4h = pd.read_parquet(cur / "bars_4h.parquet")
    bars_daily = pd.read_parquet(cur / "bars_daily.parquet")
    indices_1d = pd.read_parquet(cur / "indices_1d.parquet")
    sectors = pd.read_parquet(cur / "fundamentals_tv.parquet")[["symbol", "sector"]]

    panel, feat_cols = build_v4_1h_panel(bars_1h, bars_4h, bars_daily, indices_1d, sectors, min_date="2023-01-01")
    g_op = panel.groupby("symbol", sort=False)["open"]
    panel["fwd8"] = (g_op.shift(-(HORIZON + 1)) / g_op.shift(-1) - 1.0).astype(np.float32)
    panel["exit_date"] = panel.groupby("symbol", sort=False)["date"].shift(-(HORIZON + 1)).fillna("9999-99-99").astype(str)
    print(f"V4 1H panel ready: shape={panel.shape} features={len(feat_cols)}", flush=True)

    monthly_results: dict[str, Any] = {}
    for m in [x.strip() for x in args.months.split(",") if x.strip()]:
        monthly_results[m] = _eval_month(panel, bars_1h, feat_cols, m, stride=args.stride, tmp_dir=tmp_dir)

    export_dir = data_dir / "export"
    if monthly_results:
        out_summary = {"updated_at": datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), "features": len(feat_cols), "months": {}}
        for m, res in monthly_results.items():
            compact = {k: v for k, v in res.items() if k != "runs"}
            if "runs" in res:
                compact["runs"] = {rk: {k2: v2 for k2, v2 in rv.items() if k2 != "entries"} for rk, rv in res["runs"].items()}
            out_summary["months"][m] = compact
        (export_dir / "backtest_months_v4.json").write_text(json.dumps(out_summary, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        if "2026-11" in monthly_results and "runs" in monthly_results["2026-11"]:
            (export_dir / "backtest_nov2026.json").write_text(json.dumps(monthly_results["2026-11"], indent=2, allow_nan=False) + "\n", encoding="utf-8")

    if args.export_production:
        print("=== EXPORTING V4 1H ENSEMBLE ONNX (6 models) ===", flush=True)
        exp = _export_production(panel, feat_cols, data_dir / "models", export_dir, stride=args.stride)
        print("EXPORT SUMMARY:", exp, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
