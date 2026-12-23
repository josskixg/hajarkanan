"""Leak-free recency weighting, Platt probability calibration, and threshold selection."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from sklearn.linear_model import LogisticRegression


def compute_recency_weights(ts_utc: np.ndarray, half_life_days: float) -> np.ndarray | None:
    """Return normalized exponential recency weights (older bars decay cleanly)."""
    if half_life_days <= 0 or len(ts_utc) == 0:
        return None
    ts = np.asarray(ts_utc, dtype=np.float64)
    age_days = np.maximum(0.0, (np.nanmax(ts) - ts) / 86400.0)
    lam = math.log(2.0) / float(half_life_days)
    w = np.exp(-lam * age_days)
    mean_w = float(np.mean(w))
    return (w / mean_w).astype(np.float64) if mean_w > 1e-12 else None


def _logit(p: np.ndarray) -> np.ndarray:
    clipped = np.clip(np.asarray(p, dtype=np.float64), 1e-5, 1.0 - 1e-5)
    return np.log(clipped / (1.0 - clipped))


def fit_platt_calibrator(y_val: np.ndarray, p_val: np.ndarray) -> dict[str, float] | None:
    """Fit 1D logistic (Platt) calibration parameters on a strictly chronological inner slice."""
    mask = np.isfinite(y_val) & np.isfinite(p_val)
    yv = y_val[mask].astype(int)
    pv = p_val[mask].astype(np.float64)
    if len(yv) < 50 or len(np.unique(yv)) < 2:
        return None
    lr = LogisticRegression(C=1.0, solver="lbfgs", max_iter=200)
    lr.fit(_logit(pv).reshape(-1, 1), yv)
    return {"a": float(lr.coef_[0, 0]), "b": float(lr.intercept_[0])}


def apply_platt_calibrator(p: np.ndarray, params: dict[str, float] | None) -> np.ndarray:
    """Apply fitted Platt scaling; returns clipped input probabilities when params is None."""
    arr = np.clip(np.asarray(p, dtype=np.float64), 0.0, 1.0)
    if not params:
        return arr
    z = params["a"] * _logit(arr) + params["b"]
    z = np.clip(z, -30.0, 30.0)
    return 1.0 / (1.0 + np.exp(-z))


def select_confidence_threshold(
    y_val: np.ndarray,
    p_val: np.ndarray,
    *,
    target_precision: float = 0.80,
    min_signals: int = 20,
) -> float | None:
    """Pick the lowest probability threshold meeting target_precision on validation data."""
    mask = np.isfinite(y_val) & np.isfinite(p_val)
    yv = y_val[mask].astype(int)
    pv = p_val[mask].astype(np.float64)
    if len(yv) < min_signals or len(np.unique(yv)) < 2:
        return None
    for thr in np.linspace(0.50, 0.95, 46):
        sel = pv >= thr
        cnt = int(np.sum(sel))
        if cnt < min_signals:
            break
        prec = float(np.mean(yv[sel] == 1))
        if prec >= target_precision:
            return round(float(thr), 3)
    return None


def fit_pipeline_with_weights(pipe: Any, X: np.ndarray, y: np.ndarray, weights: np.ndarray | None) -> None:
    """Fit sklearn Pipeline passing sample_weight to the final estimator when supported."""
    if weights is None:
        pipe.fit(X, y)
        return
    last_name = pipe.steps[-1][0]
    try:
        pipe.fit(X, y, **{f"{last_name}__sample_weight": weights})
    except TypeError:
        pipe.fit(X, y)


def optional_extra_classifiers(random_state: int = 42) -> list[tuple[str, str, str, str, Any]]:
    """Return LightGBM / XGBoost candidates when installed in Colab."""
    from sklearn.impute import SimpleImputer
    from sklearn.pipeline import Pipeline

    extras: list[tuple[str, str, str, str, Any]] = []
    try:
        from lightgbm import LGBMClassifier  # type: ignore[import-not-found]

        extras.append(
            (
                "lgbm_1h_brk_v1",
                "1H Breakout LightGBM",
                "classification",
                "lightgbm",
                Pipeline(
                    [
                        ("imp", SimpleImputer(strategy="median")),
                        (
                            "clf",
                            LGBMClassifier(
                                n_estimators=400,
                                learning_rate=0.03,
                                num_leaves=31,
                                subsample_for_bin=100_000,
                                colsample_bytree=0.7,
                                subsample=0.8,
                                min_child_samples=50,
                                reg_alpha=1.0,
                                reg_lambda=2.0,
                                n_jobs=-1,
                                random_state=random_state,
                                verbose=-1,
                            ),
                        ),
                    ]
                ),
            )
        )
    except ImportError:
        pass
    try:
        from xgboost import XGBClassifier  # type: ignore[import-not-found]

        extras.append(
            (
                "xgb_1h_brk_v1",
                "1H Breakout XGBoost",
                "classification",
                "xgboost",
                Pipeline(
                    [
                        ("imp", SimpleImputer(strategy="median")),
                        (
                            "clf",
                            XGBClassifier(
                                n_estimators=400,
                                learning_rate=0.03,
                                max_depth=5,
                                colsample_bytree=0.7,
                                subsample=0.8,
                                min_child_weight=20,
                                reg_alpha=1.0,
                                reg_lambda=2.0,
                                eval_metric="logloss",
                                n_jobs=-1,
                                random_state=random_state,
                            ),
                        ),
                    ]
                ),
            )
        )
    except ImportError:
        pass
    return extras
