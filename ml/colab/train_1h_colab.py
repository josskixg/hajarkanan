"""Self-contained Google Colab trainer for hajarkanan 1H (+4H/1D context) ONNX models.

Keep train_1h_colab.py, colab_1h_features.py, colab_1h_sim.py,
colab_1h_calibrate.py, and colab_1h_export.py in the same directory.

Usage in Google Colab:
    !pip -q install numpy pandas pyarrow scikit-learn onnx onnxruntime skl2onnx
    !python train_1h_colab.py --data-dir /content/hk_1h --out-dir /content/out_1h \\
        --label-mode triple_barrier --horizon 14 --calibrate --target-precision 0.80
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from colab_1h_calibrate import (
    apply_platt_calibrator,
    compute_recency_weights,
    fit_pipeline_with_weights,
    fit_platt_calibrator,
    select_confidence_threshold,
)
from colab_1h_candidates import make_1h_candidates
from colab_1h_export import OPSET, export_pipeline_onnx
from colab_1h_features import FEATURE_NAMES_1H, build_features_and_labels
from colab_1h_sim import (
    ROUND_TRIP_COST,
    compute_classification_report,
    purged_splits,
    simulate_topk_fee_adjusted,
)
from sklearn.ensemble import IsolationForest
from sklearn.impute import SimpleImputer
from sklearn.metrics import mean_squared_error
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

logger = logging.getLogger("train_1h_colab")


def _spearman_ic(y_true: np.ndarray, y_pred: np.ndarray) -> float | None:
    mask = np.isfinite(y_true) & np.isfinite(y_pred)
    if mask.sum() < 10:
        return None
    a = pd.Series(y_true[mask]).rank().to_numpy()
    b = pd.Series(y_pred[mask]).rank().to_numpy()
    if np.std(a) < 1e-12 or np.std(b) < 1e-12:
        return None
    return float(np.corrcoef(a, b)[0, 1])


def _split_inner_cal(
    tr_ts: np.ndarray, purge: int, cal_frac: float = 0.15
) -> tuple[np.ndarray, np.ndarray]:
    if len(tr_ts) < 60:
        return tr_ts, np.array([], dtype=tr_ts.dtype)
    cal_n = max(15, int(len(tr_ts) * cal_frac))
    fit_end = len(tr_ts) - cal_n - purge
    if fit_end < 20:
        return tr_ts, np.array([], dtype=tr_ts.dtype)
    return tr_ts[:fit_end], tr_ts[fit_end + purge :]


def _print_cls_audit(mid: str, rep: dict[str, Any], bt: dict[str, Any], target_prec: float) -> None:
    p_cols = []
    for row in rep["threshold_table"]:
        if row["threshold"] in (0.60, 0.70, 0.80):
            p_str = f"{row['precision']:.1%}" if row["precision"] is not None else "n/a"
            p_cols.append(f"P>={row['threshold']:.2f}:{p_str}({row['signals']})")
    thr_t = rep["best_thr_target"]
    thr_note = f"thr{int(target_prec * 100)}={thr_t}" if thr_t is not None else f"thr{int(target_prec * 100)}=unreachable"
    print(
        f"  {mid:18s} | AUC={rep['roc_auc']:.4f} PR={rep['pr_auc']:.4f} "
        f"MajBase={rep['majority_baseline_acc']:.1%} Acc50={rep['acc_050']:.1%} "
        f"Brier={rep['brier']:.4f} | {' '.join(p_cols)} | {thr_note} | "
        f"ret={bt['total_return']:+.1%} sh={bt['sharpe']:.2f} mdd={bt['max_drawdown']:.1%} "
        f"wr={bt['win_rate']:.1%} tr={bt['trades']}"
    )


def main() -> int:
    ap = argparse.ArgumentParser(description="Train hajarkanan 1H (+4H/1D context) models & export ONNX")
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--out-dir", default="./out_1h")
    ap.add_argument("--horizon", type=int, default=8, help="Forward horizon in 1H bars")
    ap.add_argument("--breakout-thr", type=float, default=0.03)
    ap.add_argument(
        "--label-mode",
        choices=("fixed", "direction_net", "atr_breakout", "triple_barrier"),
        default="triple_barrier",
    )
    ap.add_argument("--pt-mult", type=float, default=1.5)
    ap.add_argument("--sl-mult", type=float, default=1.0)
    ap.add_argument("--keep-tb-neutral", action="store_true")
    ap.add_argument("--folds", type=int, default=4)
    ap.add_argument("--embargo", type=int, default=4)
    ap.add_argument("--half-life-days", type=float, default=365.0)
    ap.add_argument("--calibrate", action="store_true", help="Apply inner-fold Platt calibration")
    ap.add_argument("--min-prob", type=float, default=0.0, help="Confidence gate for simulator")
    ap.add_argument("--breadth-min", type=float, default=-1.0, help="Skip longs when mkt_breadth < value")
    ap.add_argument("--top-k", type=int, default=5)
    ap.add_argument("--target-precision", type=float, default=0.80)
    ap.add_argument("--no-ara-filter", action="store_true")
    ap.add_argument("--min-date", default="", help="Optional ISO date cutoff (e.g. 2023-01-01) to drop sparse legacy bars")
    ap.add_argument("--use-extra-libs", action="store_true", help="Include LightGBM/XGBoost if installed")
    ap.add_argument("--max-symbols", type=int, default=0)
    ap.add_argument("--no-zip", action="store_true")
    args = ap.parse_args()

    data_dir, out_dir = Path(args.data_dir), Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    df_1h = pd.read_parquet(data_dir / "bars_1h.parquet")
    p4, p1d = data_dir / "bars_4h.parquet", data_dir / "bars_daily.parquet"
    df_4h = pd.read_parquet(p4) if p4.exists() else pd.DataFrame()
    df_1d = pd.read_parquet(p1d) if p1d.exists() else pd.DataFrame()
    if args.max_symbols > 0:
        keep = sorted(df_1h["symbol"].unique())[: args.max_symbols]
        df_1h = df_1h[df_1h["symbol"].isin(keep)]
        df_4h = df_4h[df_4h["symbol"].isin(keep)] if not df_4h.empty else df_4h
        df_1d = df_1d[df_1d["symbol"].isin(keep)] if not df_1d.empty else df_1d

    print(
        f"Building 1H features ({len(FEATURE_NAMES_1H)} cols): rows={len(df_1h):,d} "
        f"symbols={df_1h['symbol'].nunique()} mode={args.label_mode} horizon={args.horizon}b"
    )
    panel = build_features_and_labels(
        df_1h,
        df_4h,
        df_1d,
        args.horizon,
        args.breakout_thr,
        label_mode=args.label_mode,
        pt_mult=args.pt_mult,
        sl_mult=args.sl_mult,
        round_trip_cost=ROUND_TRIP_COST,
        drop_tb_neutral=not args.keep_tb_neutral,
    )
    if args.min_date:
        panel = panel[panel["date"] >= args.min_date].copy()
    labeled = panel.dropna(subset=["fwd_exec_ret", "label_breakout", "label_excess_ret"]).reset_index(drop=True)
    splits = purged_splits(np.sort(labeled["ts_utc"].unique()), args.folds, args.horizon + 1, args.embargo)

    sim_kwargs = {
        "top_k": args.top_k,
        "breadth_min": args.breadth_min if args.breadth_min >= 0.0 else None,
        "filter_ara": not args.no_ara_filter,
        "ret_col": "sim_ret",
    }
    min_prob_arg = args.min_prob if args.min_prob > 0.0 else None
    keep_cols = ["symbol", "ts_utc", "dt_wib", "fwd_exec_ret", "sim_ret", "exec_value_idr", "prev_close_1h", "entry_open_1h", "mkt_breadth"]

    experiments: list[dict[str, Any]] = []
    best_by_task: dict[str, tuple[float, str, str, str, Any, dict[str, Any], dict[str, float] | None]] = {}
    clf_oof_preds: dict[str, tuple[float, pd.DataFrame]] = {}

    for mid, name, task, algo, pipe in make_1h_candidates(args.use_extra_libs):
        oof_parts, fold_scores = [], []
        y_col = "label_breakout" if task == "classification" else "label_excess_ret"
        for tr_ts, te_ts in splits:
            if task == "classification" and args.calibrate:
                fit_ts, cal_ts = _split_inner_cal(tr_ts, args.horizon + 1)
            else:
                fit_ts, cal_ts = tr_ts, np.array([], dtype=tr_ts.dtype)
            tr = labeled[labeled["ts_utc"].isin(fit_ts)]
            te = labeled[labeled["ts_utc"].isin(te_ts)]
            if tr.empty or te.empty:
                continue
            X_tr = tr[FEATURE_NAMES_1H].to_numpy(dtype=np.float32)
            X_te = te[FEATURE_NAMES_1H].to_numpy(dtype=np.float32)
            y_tr = tr[y_col].to_numpy(dtype=float)
            if task == "classification" and len(np.unique(y_tr)) < 2:
                continue
            sw = compute_recency_weights(tr["ts_utc"].to_numpy(), args.half_life_days)
            fit_pipeline_with_weights(pipe, X_tr, y_tr, sw)
            platt = None
            if task == "classification" and len(cal_ts) > 0:
                cal = labeled[labeled["ts_utc"].isin(cal_ts)]
                p_cal = pipe.predict_proba(cal[FEATURE_NAMES_1H].to_numpy(dtype=np.float32))[:, 1]
                platt = fit_platt_calibrator(cal[y_col].to_numpy(dtype=float), p_cal)
            if task == "classification":
                raw_p = pipe.predict_proba(X_te)[:, 1]
                preds = apply_platt_calibrator(raw_p, platt)
                rep_f = compute_classification_report(te[y_col].to_numpy(dtype=float), preds, target_precision=args.target_precision)
                fold_scores.append(rep_f["roc_auc"])
            else:
                preds = pipe.predict(X_te)
                fold_scores.append(_spearman_ic(te[y_col].to_numpy(dtype=float), preds) or 0.0)
            part = te[[*keep_cols, y_col]].copy()
            part["pred"] = preds
            oof_parts.append(part)

        if not oof_parts:
            continue
        oof = pd.concat(oof_parts, ignore_index=True)
        bt = simulate_topk_fee_adjusted(
            oof,
            "pred",
            args.horizon,
            min_score=min_prob_arg if task == "classification" else None,
            label_col="label_breakout" if task == "classification" else None,
            **sim_kwargs,
        )
        metrics: dict[str, Any] = {**bt}
        if task == "classification":
            rep = compute_classification_report(
                oof[y_col].to_numpy(dtype=float),
                oof["pred"].to_numpy(dtype=float),
                target_precision=args.target_precision,
            )
            metrics.update(rep)
            mean_sc = rep["roc_auc"]
            _print_cls_audit(mid, rep, bt, args.target_precision)
            clf_oof_preds[mid] = (mean_sc, oof)
        else:
            mean_sc = round(float(np.mean(fold_scores)), 4)
            metrics["ic"] = mean_sc
            metrics["rmse"] = round(float(math.sqrt(mean_squared_error(oof[y_col], oof["pred"]))), 5)
            print(
                f"  {mid:18s} | IC={mean_sc:.4f} RMSE={metrics['rmse']:.5f} | "
                f"ret={bt['total_return']:+.1%} sh={bt['sharpe']:.2f} mdd={bt['max_drawdown']:.1%} wr={bt['win_rate']:.1%}"
            )
        experiments.append({"id": mid, "name": name, "task_type": task, "algorithm": algo, "metrics": metrics, "fold_scores": [round(s, 4) for s in fold_scores]})
        if task == "classification" and algo in ("lightgbm", "xgboost"):
            # Track separately for leaderboard; only auto-export sklearn pipelines via skl2onnx.
            continue
        if task not in best_by_task or mean_sc > best_by_task[task][0]:
            best_by_task[task] = (mean_sc, mid, name, algo, pipe, metrics, None)

    if len(clf_oof_preds) >= 2:
        top_names = sorted(clf_oof_preds, key=lambda k: clf_oof_preds[k][0], reverse=True)[:3]
        ref_len = len(clf_oof_preds[top_names[0]][1])
        top_names = [k for k in top_names if len(clf_oof_preds[k][1]) == ref_len]
        if len(top_names) >= 2:
            base = clf_oof_preds[top_names[0]][1][[*keep_cols, "label_breakout"]].copy()
            base["pred"] = np.mean([clf_oof_preds[k][1]["pred"].to_numpy() for k in top_names], axis=0)
            ens_rep = compute_classification_report(
                base["label_breakout"].to_numpy(dtype=float),
                base["pred"].to_numpy(dtype=float),
                target_precision=args.target_precision,
            )
            ens_bt = simulate_topk_fee_adjusted(base, "pred", args.horizon, min_score=min_prob_arg, label_col="label_breakout", **sim_kwargs)
            _print_cls_audit("ens_1h_top3_v1", ens_rep, ens_bt, args.target_precision)
            experiments.append({"id": "ens_1h_top3_v1", "name": f"Ensemble Top-3 ({'+'.join(top_names)})", "task_type": "classification", "algorithm": "soft_blend", "metrics": {**ens_bt, **ens_rep}, "fold_scores": []})

    now = datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    X_all = labeled[FEATURE_NAMES_1H].to_numpy(dtype=np.float32)
    sample_idx = np.linspace(0, len(X_all) - 1, min(25, len(X_all)), dtype=int)
    X_sample = np.nan_to_num(X_all[sample_idx], nan=0.0, posinf=0.0, neginf=0.0)
    manifest_models = []

    for task, (_, mid, name, algo, pipe, metrics, _) in best_by_task.items():
        y_col = "label_breakout" if task == "classification" else "label_excess_ret"
        y_all = labeled[y_col].to_numpy(dtype=float)
        sw_all = compute_recency_weights(labeled["ts_utc"].to_numpy(), args.half_life_days)
        platt_final = None
        recommended_thr = None
        if task == "classification" and args.calibrate:
            all_ts = np.sort(labeled["ts_utc"].unique())
            fit_ts, cal_ts = _split_inner_cal(all_ts, args.horizon + 1)
            if len(cal_ts) > 0:
                cal_m = labeled["ts_utc"].isin(cal_ts).to_numpy()
                fit_m = labeled["ts_utc"].isin(fit_ts).to_numpy()
                fit_pipeline_with_weights(pipe, X_all[fit_m], y_all[fit_m], sw_all[fit_m] if sw_all is not None else None)
                p_cal = pipe.predict_proba(X_all[cal_m])[:, 1]
                platt_final = fit_platt_calibrator(y_all[cal_m], p_cal)
                recommended_thr = select_confidence_threshold(
                    y_all[cal_m], apply_platt_calibrator(p_cal, platt_final), target_precision=args.target_precision
                )
        fit_pipeline_with_weights(pipe, X_all, y_all, sw_all)
        imp_vals = [float(round(v, 8)) for v in pipe.named_steps["imp"].statistics_]
        exp = export_pipeline_onnx(mid, pipe, X_sample, out_dir, task)
        entry = {
            "id": mid,
            "name": name,
            "target": y_col,
            "task_type": task,
            "algorithm": algo,
            "version": "2",
            "trained_at": now,
            "opset": OPSET,
            "feature_names": FEATURE_NAMES_1H,
            "impute_values": imp_vals,
            "calibration": platt_final,
            "recommended_min_prob": recommended_thr,
            "metrics": metrics,
            **exp,
        }
        manifest_models.append(entry)
        print(f"  EXPORTED {mid}.onnx | parity max_abs_diff={exp['max_abs_diff']:.2e}")

    iso = Pipeline(
        [
            ("imp", SimpleImputer(strategy="median")),
            ("sc", StandardScaler()),
            ("iso", IsolationForest(n_estimators=150, contamination=0.05, random_state=42, n_jobs=-1)),
        ]
    )
    iso.fit(X_all)
    iso_exp = export_pipeline_onnx("iforest_1h_anomaly_v1", iso, X_sample, out_dir, "anomaly")
    manifest_models.append(
        {
            "id": "iforest_1h_anomaly_v1",
            "name": "1H Anomaly IsolationForest",
            "target": "unsupervised_anomaly",
            "task_type": "anomaly",
            "algorithm": "isolation_forest",
            "version": "2",
            "trained_at": now,
            "opset": OPSET,
            "feature_names": FEATURE_NAMES_1H,
            "impute_values": [float(round(v, 8)) for v in iso.named_steps["imp"].statistics_],
            "metrics": {"anomaly_rate": 0.05},
            **iso_exp,
        }
    )
    print(f"  EXPORTED iforest_1h_anomaly_v1.onnx | parity max_abs_diff={iso_exp['max_abs_diff']:.2e}")

    (out_dir / "active_manifest_1h.json").write_text(
        json.dumps({"schema_version": 1, "timeframe": "1h", "label_mode": args.label_mode, "updated_at": now, "feature_names": FEATURE_NAMES_1H, "models": manifest_models}, indent=2),
        encoding="utf-8",
    )
    (out_dir / "model_leaderboard_1h.json").write_text(
        json.dumps({"updated_at": now, "timeframe": "1h", "label_mode": args.label_mode, "horizon_bars": args.horizon, "round_trip_cost": ROUND_TRIP_COST, "target_precision": args.target_precision, "experiments": experiments}, indent=2),
        encoding="utf-8",
    )
    if not args.no_zip:
        zpath = out_dir / "hajarkanan_1h_models_export.zip"
        with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as zf:
            for p in out_dir.iterdir():
                if p.is_file() and p.name != zpath.name:
                    zf.write(p, arcname=p.name)
        print(f"BUNDLE: {zpath}")
        try:
            from google.colab import files  # type: ignore[import-not-found]

            files.download(str(zpath))
        except ImportError:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
