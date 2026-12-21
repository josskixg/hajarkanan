"""Self-contained Google Colab trainer for hajarkanan 1H (+4H/1D context) ONNX models.

Keep train_1h_colab.py, colab_1h_features.py and colab_1h_sim.py in the same
directory. Usage in Google Colab:

    !pip -q install numpy pandas pyarrow scikit-learn onnx onnxruntime skl2onnx
    !python train_1h_colab.py --data-dir /content/hk_1h --out-dir /content/out_1h

Or locally for a quick smoke check:

    uv run --directory ml python colab/train_1h_colab.py --data-dir ../data/curated \
        --out-dir /tmp/hk_1h --max-symbols 12 --folds 2
"""

from __future__ import annotations

import argparse
import json
import math
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import (
    HistGradientBoostingClassifier,
    HistGradientBoostingRegressor,
    IsolationForest,
    RandomForestClassifier,
)
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import mean_squared_error, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from colab_1h_export import OPSET, export_pipeline_onnx
from colab_1h_features import FEATURE_NAMES_1H, build_features_and_labels
from colab_1h_sim import ROUND_TRIP_COST, purged_splits, simulate_topk_fee_adjusted


def _spearman_ic(y_true: np.ndarray, y_pred: np.ndarray) -> float | None:
    mask = np.isfinite(y_true) & np.isfinite(y_pred)
    if mask.sum() < 10:
        return None
    a = pd.Series(y_true[mask]).rank().to_numpy()
    b = pd.Series(y_pred[mask]).rank().to_numpy()
    if np.std(a) < 1e-12 or np.std(b) < 1e-12:
        return None
    return float(np.corrcoef(a, b)[0, 1])


def _median_imputer() -> SimpleImputer:
    return SimpleImputer(strategy="median")


def _make_candidates() -> list[tuple[str, str, str, str, Any]]:
    hgb_c = HistGradientBoostingClassifier(
        max_iter=300,
        max_depth=5,
        learning_rate=0.04,
        l2_regularization=1.0,
        random_state=42,
    )
    hgb_r = HistGradientBoostingRegressor(
        max_iter=300,
        max_depth=5,
        learning_rate=0.04,
        l2_regularization=1.0,
        random_state=42,
    )
    return [
        (
            "hgb_1h_brk_v1",
            "1H Breakout HistGBM",
            "classification",
            "hist_gbm",
            Pipeline([("imp", _median_imputer()), ("clf", hgb_c)]),
        ),
        (
            "rf_1h_brk_v1",
            "1H Breakout RandomForest",
            "classification",
            "random_forest",
            Pipeline(
                [
                    ("imp", _median_imputer()),
                    (
                        "clf",
                        RandomForestClassifier(
                            n_estimators=200,
                            max_depth=12,
                            min_samples_leaf=30,
                            n_jobs=-1,
                            random_state=42,
                        ),
                    ),
                ]
            ),
        ),
        (
            "logreg_1h_brk_v1",
            "1H Breakout Logistic",
            "classification",
            "logistic_regression",
            Pipeline(
                [
                    ("imp", _median_imputer()),
                    ("sc", StandardScaler()),
                    ("clf", LogisticRegression(max_iter=500, C=0.5)),
                ]
            ),
        ),
        (
            "hgb_1h_rank_v1",
            "1H Excess Return HistGBM",
            "regression",
            "hist_gbm",
            Pipeline([("imp", _median_imputer()), ("reg", hgb_r)]),
        ),
        (
            "ridge_1h_rank_v1",
            "1H Excess Return Ridge",
            "regression",
            "ridge",
            Pipeline(
                [
                    ("imp", _median_imputer()),
                    ("sc", StandardScaler()),
                    ("reg", Ridge(alpha=30.0)),
                ]
            ),
        ),
    ]


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Train hajarkanan 1H (+4H/1D context) models & export ONNX"
    )
    ap.add_argument(
        "--data-dir",
        required=True,
        help="Directory holding bars_1h.parquet, bars_4h.parquet, bars_daily.parquet",
    )
    ap.add_argument("--out-dir", default="./out_1h")
    ap.add_argument("--horizon", type=int, default=8, help="Forward horizon in 1H bars")
    ap.add_argument("--breakout-thr", type=float, default=0.03)
    ap.add_argument("--folds", type=int, default=4)
    ap.add_argument("--embargo", type=int, default=4)
    ap.add_argument(
        "--max-symbols", type=int, default=0, help="Cap for quick smoke tests"
    )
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
        f"Building 1H features: rows={len(df_1h):,d} "
        f"symbols={df_1h['symbol'].nunique()} horizon={args.horizon}b "
        f"thr={args.breakout_thr:.2%}"
    )
    panel = build_features_and_labels(
        df_1h, df_4h, df_1d, args.horizon, args.breakout_thr
    )
    labeled = panel.dropna(
        subset=["fwd_exec_ret", "label_breakout", "label_excess_ret"]
    ).reset_index(drop=True)
    splits = purged_splits(
        np.sort(labeled["ts_utc"].unique()),
        args.folds,
        args.horizon + 1,
        args.embargo,
    )

    experiments, best_by_task = [], {}
    for mid, name, task, algo, pipe in _make_candidates():
        oof_parts, fold_scores = [], []
        for tr_ts, te_ts in splits:
            tr = labeled[labeled["ts_utc"].isin(tr_ts)]
            te = labeled[labeled["ts_utc"].isin(te_ts)]
            X_tr = tr[FEATURE_NAMES_1H].to_numpy(dtype=np.float32)
            X_te = te[FEATURE_NAMES_1H].to_numpy(dtype=np.float32)
            y_col = "label_breakout" if task == "classification" else "label_excess_ret"
            pipe.fit(X_tr, tr[y_col].to_numpy(dtype=float))
            preds = (
                pipe.predict_proba(X_te)[:, 1]
                if task == "classification"
                else pipe.predict(X_te)
            )
            if task == "classification":
                sc = float(roc_auc_score(te[y_col], preds))
            else:
                sc = _spearman_ic(te[y_col].to_numpy(dtype=float), preds) or 0.0
            fold_scores.append(sc)
            part = te[
                [
                    "symbol",
                    "ts_utc",
                    "dt_wib",
                    "fwd_exec_ret",
                    "exec_value_idr",
                    y_col,
                ]
            ].copy()
            part["pred"] = preds
            oof_parts.append(part)

        oof = pd.concat(oof_parts, ignore_index=True)
        bt = simulate_topk_fee_adjusted(oof, "pred", args.horizon)
        mean_sc = round(float(np.mean(fold_scores)), 4)
        metrics: dict[str, Any] = {**bt}
        if task == "classification":
            metrics["auc"] = mean_sc
        else:
            metrics["ic"] = mean_sc
            metrics["rmse"] = round(
                float(
                    math.sqrt(mean_squared_error(oof["label_excess_ret"], oof["pred"]))
                ),
                5,
            )
        print(
            f"  {mid:18s} | {task:14s} | "
            f"{'AUC' if task == 'classification' else 'IC'}={mean_sc:.4f} | "
            f"ret={bt['total_return']:+.2%} | sharpe={bt['sharpe']:.2f} | "
            f"mdd={bt['max_drawdown']:.2%} | exp={bt['avg_exposure']:.2f}"
        )
        experiments.append(
            {
                "id": mid,
                "name": name,
                "task_type": task,
                "algorithm": algo,
                "metrics": metrics,
                "fold_scores": [round(s, 4) for s in fold_scores],
            }
        )
        if task not in best_by_task or mean_sc > best_by_task[task][0]:
            best_by_task[task] = (mean_sc, mid, name, algo, pipe, metrics)

    now = datetime.now(tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    X_all = labeled[FEATURE_NAMES_1H].to_numpy(dtype=np.float32)
    sample_idx = np.linspace(0, len(X_all) - 1, min(25, len(X_all)), dtype=int)
    X_sample = np.nan_to_num(X_all[sample_idx], nan=0.0, posinf=0.0, neginf=0.0)
    manifest_models = []
    for task, (_, mid, name, algo, pipe, metrics) in best_by_task.items():
        y_col = "label_breakout" if task == "classification" else "label_excess_ret"
        pipe.fit(X_all, labeled[y_col].to_numpy(dtype=float))
        imp_vals = [float(round(v, 8)) for v in pipe.named_steps["imp"].statistics_]
        exp = export_pipeline_onnx(mid, pipe, X_sample, out_dir, task)
        manifest_models.append(
            {
                "id": mid,
                "name": name,
                "target": y_col,
                "task_type": task,
                "algorithm": algo,
                "version": "1",
                "trained_at": now,
                "opset": OPSET,
                "feature_names": FEATURE_NAMES_1H,
                "impute_values": imp_vals,
                "metrics": metrics,
                **exp,
            }
        )
        print(f"  EXPORTED {mid}.onnx | parity max_abs_diff={exp['max_abs_diff']:.2e}")

    iso = Pipeline(
        [
            ("imp", SimpleImputer(strategy="median")),
            ("sc", StandardScaler()),
            (
                "iso",
                IsolationForest(
                    n_estimators=150,
                    contamination=0.05,
                    random_state=42,
                    n_jobs=-1,
                ),
            ),
        ]
    )
    iso.fit(X_all)
    iso_exp = export_pipeline_onnx(
        "iforest_1h_anomaly_v1", iso, X_sample, out_dir, "anomaly"
    )
    manifest_models.append(
        {
            "id": "iforest_1h_anomaly_v1",
            "name": "1H Anomaly IsolationForest",
            "target": "unsupervised_anomaly",
            "task_type": "anomaly",
            "algorithm": "isolation_forest",
            "version": "1",
            "trained_at": now,
            "opset": OPSET,
            "feature_names": FEATURE_NAMES_1H,
            "impute_values": [
                float(round(v, 8)) for v in iso.named_steps["imp"].statistics_
            ],
            "metrics": {"anomaly_rate": 0.05},
            **iso_exp,
        }
    )
    print(
        f"  EXPORTED iforest_1h_anomaly_v1.onnx | "
        f"parity max_abs_diff={iso_exp['max_abs_diff']:.2e}"
    )

    manifest = {
        "schema_version": 1,
        "timeframe": "1h",
        "updated_at": now,
        "feature_names": FEATURE_NAMES_1H,
        "models": manifest_models,
    }
    (out_dir / "active_manifest_1h.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )
    leaderboard = {
        "updated_at": now,
        "timeframe": "1h",
        "horizon_bars": args.horizon,
        "breakout_thr": args.breakout_thr,
        "round_trip_cost": ROUND_TRIP_COST,
        "experiments": experiments,
    }
    (out_dir / "model_leaderboard_1h.json").write_text(
        json.dumps(leaderboard, indent=2), encoding="utf-8"
    )

    if not args.no_zip:
        zpath = out_dir / "hajarkanan_1h_models_export.zip"
        with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as zf:
            for p in out_dir.iterdir():
                if p.is_file() and p.name != zpath.name:
                    zf.write(p, arcname=p.name)
        print(f"BUNDLE: {zpath}")
        try:
            from google.colab import files  # type: ignore

            files.download(str(zpath))
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
