"""Multi-timeframe purged walk-forward trainer, IHSG ablation, and ONNX exporter."""

from __future__ import annotations

import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import onnx
import onnxruntime as ort
import pandas as pd
from skl2onnx import convert_sklearn
from skl2onnx.common.data_types import FloatTensorType
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.metrics import (
    average_precision_score,
    balanced_accuracy_score,
    roc_auc_score,
)
from sklearn.pipeline import Pipeline

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "colab"))
from colab_1h_sim import purged_splits

ROUND_TRIP_COST = 0.006


def _report_metrics(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    ret_arr: np.ndarray,
    folds: np.ndarray,
    thrs: tuple[float, ...] = (0.50, 0.60, 0.70, 0.75, 0.80),
) -> dict[str, Any]:
    m = np.isfinite(y_true) & np.isfinite(y_prob) & np.isfinite(ret_arr)
    yt, yp, rt, fk = y_true[m].astype(int), y_prob[m], ret_arr[m], folds[m]
    if len(yt) == 0 or len(np.unique(yt)) < 2:
        return {"n": len(yt), "auc": 0.5, "pr_auc": 0.0, "base_rate": 0.0, "maj_acc": 0.0, "acc_50": 0.0, "bacc_50": 0.5, "thrs": {}, "fold_auc": []}
    base = float(np.mean(yt))
    pred50 = (yp >= 0.50).astype(int)
    tbl: dict[str, dict[str, Any]] = {}
    for t in thrs:
        sel = yp >= t
        cnt = int(np.sum(sel))
        if cnt == 0:
            tbl[f"{t:.2f}"] = {"n": 0, "prec": None, "wr_net": None, "ev_net": None}
            continue
        tbl[f"{t:.2f}"] = {
            "n": cnt,
            "prec": round(float(np.mean(yt[sel] == 1)), 4),
            "wr_net": round(float(np.mean((rt[sel] - ROUND_TRIP_COST) > 0)), 4),
            "ev_net": round(float(np.mean(rt[sel] - ROUND_TRIP_COST)), 5),
        }
    f_aucs = []
    for k in sorted(np.unique(fk)):
        km = fk == k
        if km.sum() > 20 and len(np.unique(yt[km])) >= 2:
            f_aucs.append(round(float(roc_auc_score(yt[km], yp[km])), 4))
    return {
        "n": len(yt),
        "auc": round(float(roc_auc_score(yt, yp)), 4),
        "pr_auc": round(float(average_precision_score(yt, yp)), 4),
        "base_rate": round(base, 4),
        "maj_acc": round(max(base, 1.0 - base), 4),
        "acc_50": round(float(np.mean(pred50 == yt)), 4),
        "bacc_50": round(float(balanced_accuracy_score(yt, pred50)), 4),
        "thrs": tbl,
        "fold_auc": f_aucs,
    }


def _export_onnx_and_score_latest(
    model_id: str,
    pipe: Pipeline,
    X_sample: np.ndarray,
    X_latest: np.ndarray,
    feat_cols: list[str],
    models_dir: Path,
) -> tuple[dict[str, Any], np.ndarray, float]:
    models_dir.mkdir(parents=True, exist_ok=True)
    onnx_model = convert_sklearn(
        pipe,
        initial_types=[("float_input", FloatTensorType([None, len(feat_cols)]))],
        target_opset={"": 15, "ai.onnx.ml": 3},
        options={id(pipe): {"zipmap": False}},
    )
    onnx.checker.check_model(onnx_model)
    out_p = models_dir / f"{model_id}.onnx"
    out_p.write_bytes(onnx_model.SerializeToString())

    sess = ort.InferenceSession(str(out_p), providers=["CPUExecutionProvider"])
    in_name = sess.get_inputs()[0].name
    out_name = next(o.name for o in sess.get_outputs() if "prob" in o.name.lower())
    sk_p = pipe.predict_proba(X_sample)[:, 1].astype(np.float64)
    ort_p = np.asarray(sess.run([out_name], {in_name: X_sample})[0][:, 1], dtype=np.float64)
    diff = float(np.max(np.abs(sk_p - ort_p)))

    imp_stats = pipe.named_steps["imp"].statistics_
    X_lat = np.where(np.isfinite(X_latest), X_latest, imp_stats[None, :]).astype(np.float32)
    lat_preds = np.asarray(sess.run([out_name], {in_name: X_lat})[0][:, 1], dtype=np.float64)

    golden = {
        "model_id": model_id,
        "feature_names": feat_cols,
        "samples": [
            {"input": [round(float(v), 7) for v in X_sample[i]], "expected_output": float(ort_p[i])}
            for i in range(len(X_sample))
        ],
        "tolerance": 0.0001,
    }
    (models_dir / f"{model_id}.golden.json").write_text(json.dumps(golden, indent=2), encoding="utf-8")
    meta = {
        "onnx_file": out_p.name,
        "golden_file": f"{model_id}.golden.json",
        "input_name": in_name,
        "output_name": out_name,
        "output_kind": "probability_pos",
        "output_index": 1,
        "score_direction": "higher_better",
        "impute_values": [float(round(v, 8)) for v in imp_stats],
        "parity_max_abs_diff": diff,
    }
    return meta, lat_preds, diff


def train_timeframe_suite(
    tf: str,
    panel: pd.DataFrame,
    feat_cols: list[str],
    *,
    horizon: int,
    brk_thr: float,
    key_col: str,
    models_dir: Path,
    n_folds: int = 3,
    train_stride: int = 1,
    max_iter: int = 200,
    max_depth: int = 5,
    export: bool = True,
) -> dict[str, Any]:
    """Train breakout + crash (+ bigmove) HistGBM suite for one timeframe."""
    t0 = time.time()
    work = panel.sort_values(["symbol", key_col]).reset_index(drop=True)
    g_open = work.groupby("symbol", sort=False)["open"]
    entry_open = g_open.shift(-1)
    fwd = (g_open.shift(-(horizon + 1)) / entry_open - 1.0).to_numpy(dtype=np.float32)
    keys = work[key_col].to_numpy()
    if key_col == "date":
        uniq_keys = np.sort(np.unique(keys[np.isfinite(fwd)]))
        splits = purged_splits(uniq_keys, n_folds, horizon + 1, 2)
    else:
        uniq_keys = np.sort(np.unique(keys[np.isfinite(fwd)]))
        splits = purged_splits(uniq_keys, n_folds, horizon + 1, 4)

    active_cols = [c for c in feat_cols if work[c].notna().any()]
    X_all = work[active_cols].to_numpy(dtype=np.float32)
    latest_idx = work.groupby("symbol", sort=False)[key_col].idxmax().to_numpy()
    X_latest = work.iloc[latest_idx][active_cols].to_numpy(dtype=np.float32)
    X_sample = np.nan_to_num(X_latest[:25], nan=0.0, posinf=0.0, neginf=0.0)

    hp = {"max_iter": max_iter, "max_depth": max_depth, "learning_rate": 0.04, "min_samples_leaf": 60, "l2_regularization": 3.0}
    targets = [
        ("brk", f"hgb_{tf}_brk_ihsg_v3", np.where(np.isfinite(fwd), (fwd >= brk_thr).astype(np.float32), np.nan), fwd),
        ("crash", f"hgb_{tf}_crash_ihsg_v3", np.where(np.isfinite(fwd), (fwd <= -brk_thr).astype(np.float32), np.nan), -fwd),
    ]

    results: dict[str, Any] = {"timeframe": tf, "horizon": horizon, "brk_thr": brk_thr, "features": len(active_cols), "rows": len(work), "models": {}}
    oof_store: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    lat_store: dict[str, np.ndarray] = {}

    for role, mid, y_arr, ret_arr in targets:
        preds = np.full(len(work), np.nan, dtype=np.float32)
        fold_arr = np.zeros(len(work), dtype=np.int8)
        for k, (tr_k, te_k) in enumerate(splits, 1):
            tr_m = (keys >= tr_k[0]) & (keys <= tr_k[-1]) & np.isfinite(y_arr)
            te_m = (keys >= te_k[0]) & (keys <= te_k[-1])
            tr_idx = np.flatnonzero(tr_m)[:: max(1, train_stride)]
            te_idx = np.flatnonzero(te_m)
            clf = HistGradientBoostingClassifier(**hp, random_state=42)
            clf.fit(X_all[tr_idx], y_arr[tr_idx])
            preds[te_idx] = clf.predict_proba(X_all[te_idx])[:, 1].astype(np.float32)
            fold_arr[te_idx] = k
        metrics = _report_metrics(y_arr, preds, ret_arr, fold_arr)
        oof_store[role] = (preds, fold_arr)
        entry: dict[str, Any] = {"id": mid, "role": role, "metrics": metrics}
        if export:
            m_all = np.isfinite(y_arr)
            fit_idx = np.flatnonzero(m_all)[:: max(1, train_stride)]
            pipe = Pipeline([("imp", SimpleImputer(strategy="median")), ("clf", HistGradientBoostingClassifier(**hp, random_state=42))])
            pipe.fit(X_all[fit_idx], y_arr[fit_idx])
            exp_meta, lat_p, diff = _export_onnx_and_score_latest(mid, pipe, X_sample, X_latest, active_cols, models_dir)
            entry.update(exp_meta)
            entry["feature_names"] = active_cols
            entry["trained_at"] = datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
            lat_store[role] = lat_p
            print(f"  [{tf:3s}] {mid:24s} | AUC={metrics['auc']:.4f} PR={metrics['pr_auc']:.4f} Acc50={metrics['acc_50']:.3f} Maj={metrics['maj_acc']:.3f} | P70={metrics['thrs']['0.70']} P75={metrics['thrs']['0.75']} | parity={diff:.2e}", flush=True)
        else:
            print(f"  [{tf:3s}] {mid:24s} | AUC={metrics['auc']:.4f} PR={metrics['pr_auc']:.4f} Acc50={metrics['acc_50']:.3f} Maj={metrics['maj_acc']:.3f} | P70={metrics['thrs']['0.70']} P75={metrics['thrs']['0.75']}", flush=True)
        results["models"][role] = entry

    # Evaluate combined high-conviction rule (p_brk >= 0.70/0.75 AND p_crash < 0.25) honestly OOF!
    pb, fk = oof_store["brk"]
    pc, _ = oof_store["crash"]
    combo: dict[str, Any] = {}
    for thr in (0.60, 0.65, 0.70, 0.75, 0.80):
        sel = (fk > 0) & np.isfinite(pb) & np.isfinite(pc) & np.isfinite(fwd) & (pb >= thr) & (pc < 0.25)
        cnt = int(np.sum(sel))
        if cnt == 0:
            combo[f"{thr:.2f}"] = {"n": 0, "hit": None, "wr_net": None, "ev_net": None}
        else:
            combo[f"{thr:.2f}"] = {
                "n": cnt,
                "hit": round(float(np.mean(fwd[sel] >= brk_thr)), 4),
                "wr_net": round(float(np.mean((fwd[sel] - ROUND_TRIP_COST) > 0)), 4),
                "ev_net": round(float(np.mean(fwd[sel] - ROUND_TRIP_COST)), 5),
            }
    results["combo_crash_lt_25"] = combo
    results["elapsed_sec"] = round(time.time() - t0, 1)

    if export and "brk" in lat_store and "crash" in lat_store:
        lat = work.iloc[latest_idx][["symbol", "dt_wib", "close", "value_idr", "mkt_breadth"]].copy().reset_index(drop=True)
        if "ihsg_trend_up" in work.columns:
            lat["ihsg_trend_up"] = work.iloc[latest_idx]["ihsg_trend_up"].to_numpy()
            lat["ihsg_ma_dist_20"] = np.round(work.iloc[latest_idx]["ihsg_ma_dist_20"].to_numpy(dtype=float), 4)
        lat["p_brk"] = np.round(lat_store["brk"], 4)
        lat["p_crash"] = np.round(lat_store["crash"], 4)
        lat["edge_score"] = np.round(lat["p_brk"] - 0.7 * lat["p_crash"], 4)
        lat["signal"] = np.where(
            (lat["p_brk"] >= 0.75) & (lat["p_crash"] < 0.25), "high_conviction_buy",
            np.where((lat["p_brk"] >= 0.50) & (lat["p_crash"] < 0.25), "buy_watch",
            np.where(lat["p_crash"] >= 0.60, "crash_risk", "neutral"))
        )
        results["latest_signals"] = lat.sort_values("edge_score", ascending=False).to_dict(orient="records")
    return results
