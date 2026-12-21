"""Multi-target model training, purged walk-forward CV, backtesting, and leaderboard export."""

from __future__ import annotations

import logging
import math
import pickle
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import mean_squared_error, roc_auc_score

from hajarkanan_ml.backtest import BacktestConfig, run_backtest
from hajarkanan_ml.config import Settings
from hajarkanan_ml.export_onnx import ExportSpec, export_bundle_to_manifest
from hajarkanan_ml.features import FEATURE_NAMES
from hajarkanan_ml.idx_rules import DEFAULT_BUY_FEE, DEFAULT_SELL_FEE, LOT_SIZE
from hajarkanan_ml.labels import add_forward_labels
from hajarkanan_ml.model_candidates import (
    ModelCandidate,
    apply_impute,
    build_candidates,
    compute_impute_values,
    predict_scores,
    rank_ic,
)
from hajarkanan_ml.storage import utc_now_iso, write_json_atomic
from hajarkanan_ml.validation import WalkForwardFold, purged_walk_forward_splits

logger = logging.getLogger(__name__)

BUNDLE_FILENAME = "trained_bundle.pkl"


def _fit_anomaly_candidate(
    cand: ModelCandidate,
    liq: pd.DataFrame,
    feature_names: list[str],
    trained_at: str,
) -> tuple[ExportSpec, dict[str, Any]]:
    anom_df = liq.sort_values(["date", "symbol"]).reset_index(drop=True)
    X_raw = anom_df[feature_names].to_numpy(dtype=np.float32)
    imp = compute_impute_values(X_raw)
    X_anom = apply_impute(X_raw, imp)
    est = cand.make_estimator()
    est.fit(X_anom)
    scores = predict_scores(est, X_anom, "anomaly")
    cutoff = float(np.quantile(scores, 0.05))
    tail_rate = float(np.mean(scores <= cutoff))

    exp_entry = {
        "id": cand.model_id,
        "name": cand.name,
        "target": cand.target,
        "task_type": cand.task_type,
        "algorithm": cand.algorithm,
        "is_active": False,
        "trained_at": trained_at,
        "train_range": f"{anom_df['date'].min()}..{anom_df['date'].max()}",
        "test_range": f"{anom_df['date'].min()}..{anom_df['date'].max()}",
        "metrics": {
            "auc": None,
            "ic": None,
            "rmse": None,
            "anomaly_rate": round(tail_rate, 4),
            "total_return": None,
            "cagr": None,
            "sharpe": None,
            "max_drawdown": None,
            "win_rate": None,
            "profit_factor": None,
            "trades": 0,
        },
        "folds": [],
        "equity_curve": [],
    }
    spec = ExportSpec(
        model_id=cand.model_id,
        name=cand.name,
        target=cand.target,
        task_type=cand.task_type,
        algorithm=cand.algorithm,
        version="1",
        trained_at=trained_at,
        estimator=est,
        feature_names=feature_names,
        impute_values=imp.tolist(),
        score_direction=cand.score_direction,
        metrics={"anomaly_rate": round(tail_rate, 4)},
        sample_X=X_anom[-min(50, len(X_anom)) :],
    )
    return spec, exp_entry


def _evaluate_supervised_candidate(
    cand: ModelCandidate,
    sup: pd.DataFrame,
    X_sup_raw: np.ndarray,
    folds: list[WalkForwardFold],
    bt_base_cfg: BacktestConfig,
    feature_names: list[str],
    trained_at: str,
) -> tuple[float, ExportSpec, dict[str, Any]] | None:
    if cand.target not in sup.columns:
        return None
    y_all = sup[cand.target].to_numpy(dtype=np.float64)
    oof_frames: list[pd.DataFrame] = []
    fold_records: list[dict[str, Any]] = []

    for f in folds:
        X_tr_raw, X_te_raw = X_sup_raw[f.train_idx], X_sup_raw[f.test_idx]
        y_tr, y_te = y_all[f.train_idx], y_all[f.test_idx]
        imp_fold = compute_impute_values(X_tr_raw)
        X_tr = apply_impute(X_tr_raw, imp_fold)
        X_te = apply_impute(X_te_raw, imp_fold)
        if cand.task_type == "classification" and len(np.unique(y_tr)) < 2:
            continue

        est = cand.make_estimator()
        est.fit(X_tr, y_tr)
        preds = predict_scores(est, X_te, cand.task_type)

        test_slice = sup.iloc[f.test_idx][
            ["date", "symbol", "close", "adj_close", "high", "low", "volume", "is_suspended", "in_liquid_universe"]
        ].copy()
        test_slice["y_true"] = y_te
        test_slice["score"] = preds
        oof_frames.append(test_slice)

        bt_fold = run_backtest(
            test_slice,
            score_col="score",
            cfg=BacktestConfig(**{**bt_base_cfg.__dict__, "score_direction": cand.score_direction}),
        )
        if cand.task_type == "classification":
            metric_name = "auc"
            metric_val = float(roc_auc_score(y_te, preds)) if len(np.unique(y_te)) >= 2 else 0.5
        else:
            metric_name = "ic"
            metric_val = rank_ic(y_te, preds, test_slice["date"].to_numpy())

        fold_records.append(
            {
                "fold": f.fold,
                "train_end": f.train_end,
                "test_start": f.test_start,
                "test_end": f.test_end,
                "score": round(metric_val, 4),
                "metric_name": metric_name,
                "return_pct": round(float(bt_fold["total_return"]), 6),
                "trades": int(bt_fold["trades"]),
            }
        )

    if not oof_frames:
        logger.warning("Skipping %s: no valid CV folds", cand.model_id)
        return None

    oof_df = pd.concat(oof_frames, ignore_index=True).sort_values(["date", "symbol"]).reset_index(drop=True)
    bt_all = run_backtest(
        oof_df,
        score_col="score",
        cfg=BacktestConfig(**{**bt_base_cfg.__dict__, "score_direction": cand.score_direction}),
    )

    if cand.task_type == "classification":
        auc_val = float(roc_auc_score(oof_df["y_true"], oof_df["score"])) if oof_df["y_true"].nunique() >= 2 else 0.5
        ic_val, rmse_val, selection_score = None, None, auc_val
        manifest_metrics = {
            "auc": round(auc_val, 4),
            "sharpe": bt_all["sharpe"],
            "max_drawdown": bt_all["max_drawdown"],
            "total_return": bt_all["total_return"],
            "win_rate": bt_all["win_rate"],
            "trades": bt_all["trades"],
        }
    else:
        auc_val = None
        ic_val = rank_ic(oof_df["y_true"].to_numpy(), oof_df["score"].to_numpy(), oof_df["date"].to_numpy())
        rmse_val = float(math.sqrt(mean_squared_error(oof_df["y_true"], oof_df["score"])))
        selection_score = ic_val
        manifest_metrics = {
            "ic": round(ic_val, 4),
            "rmse": round(rmse_val, 6),
            "sharpe": bt_all["sharpe"],
            "max_drawdown": bt_all["max_drawdown"],
            "total_return": bt_all["total_return"],
            "win_rate": bt_all["win_rate"],
            "trades": bt_all["trades"],
        }

    curve = bt_all["equity_curve"]
    if len(curve) > 600:
        curve = [curve[i] for i in np.linspace(0, len(curve) - 1, 600, dtype=int)]

    exp_entry = {
        "id": cand.model_id,
        "name": cand.name,
        "target": cand.target,
        "task_type": cand.task_type,
        "algorithm": cand.algorithm,
        "is_active": False,
        "trained_at": trained_at,
        "train_range": f"{folds[0].train_start}..{folds[-1].train_end}",
        "test_range": f"{folds[0].test_start}..{folds[-1].test_end}",
        "metrics": {
            "auc": round(auc_val, 4) if auc_val is not None else None,
            "ic": round(ic_val, 4) if ic_val is not None else None,
            "rmse": round(rmse_val, 6) if rmse_val is not None else None,
            "total_return": bt_all["total_return"],
            "cagr": bt_all["cagr"],
            "sharpe": bt_all["sharpe"],
            "max_drawdown": bt_all["max_drawdown"],
            "win_rate": bt_all["win_rate"],
            "profit_factor": bt_all["profit_factor"],
            "trades": bt_all["trades"],
        },
        "folds": fold_records,
        "equity_curve": curve,
    }

    if cand.task_type == "classification" and len(np.unique(y_all)) < 2:
        return None
    imp_full = compute_impute_values(X_sup_raw)
    X_sup_full = apply_impute(X_sup_raw, imp_full)
    final_est = cand.make_estimator()
    final_est.fit(X_sup_full, y_all)

    spec = ExportSpec(
        model_id=cand.model_id,
        name=cand.name,
        target=cand.target,
        task_type=cand.task_type,
        algorithm=cand.algorithm,
        version="1",
        trained_at=trained_at,
        estimator=final_est,
        feature_names=feature_names,
        impute_values=imp_full.tolist(),
        score_direction=cand.score_direction,
        metrics=manifest_metrics,
        sample_X=X_sup_full[-min(50, len(X_sup_full)) :],
    )
    return selection_score, spec, exp_entry


def train_and_evaluate(
    features_df: pd.DataFrame,
    settings: Settings,
    *,
    n_splits: int = 4,
    horizon: int = 5,
    embargo_days: int = 2,
    breakout_threshold: float = 0.05,
    random_state: int = 42,
    export_onnx: bool = True,
) -> dict[str, Any]:
    """Train multi-target models on liquid point-in-time rows and export artifacts."""
    settings.ensure_dirs()
    trained_at = utc_now_iso()
    labeled = add_forward_labels(features_df, horizon=horizon, breakout_threshold=breakout_threshold)
    liq = labeled[labeled["in_liquid_universe"].astype(bool) & (~labeled["is_suspended"].astype(bool))].copy()
    if len(liq) < 100:
        raise ValueError(f"Not enough liquid rows ({len(liq)}) to train models. Fetch more symbols or history.")

    feature_names = list(FEATURE_NAMES)
    sup_mask = liq[f"label_breakout_{horizon}d"].notna() & liq[f"label_excess_ret_{horizon}d"].notna()
    sup = liq.loc[sup_mask].sort_values(["date", "symbol"]).reset_index(drop=True)
    X_sup_raw = sup[feature_names].to_numpy(dtype=np.float32)

    folds = purged_walk_forward_splits(sup["date"], n_splits=n_splits, purge_days=horizon, embargo_days=embargo_days)
    if not folds:
        raise ValueError("Purged walk-forward CV produced zero valid folds.")

    bt_base_cfg = BacktestConfig(
        top_k=max(1, min(5, int(sup["symbol"].nunique() // 2) or 1)),
        rebalance_every_days=horizon,
        buy_fee=DEFAULT_BUY_FEE,
        sell_fee=DEFAULT_SELL_FEE,
        lot_size=LOT_SIZE,
    )

    experiments: list[dict[str, Any]] = []
    fitted_specs: list[ExportSpec] = []
    best_by_task: dict[str, tuple[float, ExportSpec, dict[str, Any]]] = {}

    for cand in build_candidates(random_state=random_state):
        if cand.task_type == "anomaly":
            spec, exp_entry = _fit_anomaly_candidate(cand, liq, feature_names, trained_at)
            experiments.append(exp_entry)
            best_by_task["anomaly"] = (1.0, spec, exp_entry)
            continue
        res = _evaluate_supervised_candidate(cand, sup, X_sup_raw, folds, bt_base_cfg, feature_names, trained_at)
        if res is None:
            continue
        selection_score, spec, exp_entry = res
        experiments.append(exp_entry)
        prev = best_by_task.get(cand.task_type)
        if prev is None or selection_score > prev[0]:
            best_by_task[cand.task_type] = (selection_score, spec, exp_entry)

    for task_key in ("classification", "regression", "anomaly"):
        if task_key in best_by_task:
            _, spec, exp_entry = best_by_task[task_key]
            exp_entry["is_active"] = True
            fitted_specs.append(spec)

    bundle_path = settings.curated_dir / BUNDLE_FILENAME
    with bundle_path.open("wb") as fh:
        pickle.dump({"feature_names": feature_names, "specs": fitted_specs}, fh)

    leaderboard = {
        "updated_at": trained_at,
        "backtest_assumptions": {
            "buy_fee": DEFAULT_BUY_FEE,
            "sell_fee": DEFAULT_SELL_FEE,
            "lot_size": LOT_SIZE,
            "tick_size_rules": "IDX standard 5-tier fraction (<200:1, 200-499:2, 500-1999:5, 2000-4999:10, >=5000:25)",
            "ara_arb_filtered": True,
            "cv_method": "purged_walk_forward",
            "purge_days": horizon,
            "embargo_days": embargo_days,
            "top_k": bt_base_cfg.top_k,
            "rebalance_every_days": horizon,
        },
        "experiments": experiments,
    }
    write_json_atomic(settings.leaderboard_json, leaderboard)

    export_result = export_bundle_to_manifest(fitted_specs, settings, feature_names) if (export_onnx and fitted_specs) else None
    return {
        "experiments_count": len(experiments),
        "active_models": [s.model_id for s in fitted_specs],
        "leaderboard_path": str(settings.leaderboard_json),
        "bundle_path": str(bundle_path),
        "export_result": export_result,
    }


def export_saved_bundle(settings: Settings, *, opset: int | None = None) -> dict[str, Any]:
    """Re-export ONNX models and manifest from saved `trained_bundle.pkl`."""
    bundle_path: Path = settings.curated_dir / BUNDLE_FILENAME
    if not bundle_path.exists():
        raise FileNotFoundError(f"No trained bundle found at {bundle_path}. Run `hajarkanan-ml train` first.")
    with bundle_path.open("rb") as fh:
        bundle = pickle.load(fh)
    return export_bundle_to_manifest(bundle["specs"], settings, bundle["feature_names"], opset=opset)
