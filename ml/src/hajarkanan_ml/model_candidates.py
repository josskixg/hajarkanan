"""Model candidate registry and preprocessing/scoring helpers."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import (
    HistGradientBoostingClassifier,
    HistGradientBoostingRegressor,
    IsolationForest,
    RandomForestClassifier,
    RandomForestRegressor,
)
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import RobustScaler, StandardScaler


@dataclass
class ModelCandidate:
    model_id: str
    name: str
    target: str
    task_type: str        # "classification" | "regression" | "anomaly"
    algorithm: str
    score_direction: str  # "higher_better" | "lower_better"
    make_estimator: Any   # zero-arg factory returning sklearn estimator


def compute_impute_values(X: np.ndarray) -> np.ndarray:
    """Compute finite median imputation vector, defaulting all-NaN columns to 0.0."""
    n_features = X.shape[1]
    imp = np.zeros(n_features, dtype=np.float32)
    for j in range(n_features):
        col = X[:, j]
        finite = col[np.isfinite(col)]
        imp[j] = float(np.median(finite)) if len(finite) > 0 else 0.0
    return imp


def apply_impute(X: np.ndarray, impute_values: np.ndarray) -> np.ndarray:
    arr = np.asarray(X, dtype=np.float32)
    return np.where(np.isfinite(arr), arr, impute_values[None, :]).astype(np.float32)


def rank_ic(y_true: np.ndarray, y_pred: np.ndarray, dates: np.ndarray) -> float:
    """Mean daily Spearman rank correlation between predicted score and forward return."""
    df = pd.DataFrame({"d": dates, "y": y_true, "p": y_pred}).dropna()
    ics: list[float] = []
    for _, g in df.groupby("d"):
        if len(g) < 3 or g["y"].nunique() < 2 or g["p"].nunique() < 2:
            continue
        corr = g["p"].rank().corr(g["y"].rank())
        if math.isfinite(corr):
            ics.append(float(corr))
    return float(np.mean(ics)) if ics else 0.0


def predict_scores(est: Any, X: np.ndarray, task_type: str) -> np.ndarray:
    if task_type == "classification":
        proba = est.predict_proba(X)
        return proba[:, 1].astype(np.float64) if proba.shape[1] >= 2 else proba.ravel().astype(np.float64)
    if task_type == "anomaly":
        return est.score_samples(X).astype(np.float64)
    return np.asarray(est.predict(X), dtype=np.float64).ravel()


def build_candidates(random_state: int = 42) -> list[ModelCandidate]:
    """Return the multi-target classification, ranking, and anomaly model suite."""
    return [
        ModelCandidate(
            model_id="hgb_breakout_5d_v1",
            name="Breakout 5D HistGBM Classifier",
            target="label_breakout_5d",
            task_type="classification",
            algorithm="hist_gradient_boosting",
            score_direction="higher_better",
            make_estimator=lambda: HistGradientBoostingClassifier(
                max_depth=4,
                max_iter=120,
                learning_rate=0.05,
                min_samples_leaf=20,
                l2_regularization=1.0,
                random_state=random_state,
            ),
        ),
        ModelCandidate(
            model_id="logreg_breakout_5d_v1",
            name="Breakout 5D Logistic Baseline",
            target="label_breakout_5d",
            task_type="classification",
            algorithm="logistic_regression",
            score_direction="higher_better",
            make_estimator=lambda: Pipeline(
                [
                    ("scaler", StandardScaler()),
                    ("clf", LogisticRegression(C=0.2, max_iter=500, class_weight="balanced", random_state=random_state)),
                ]
            ),
        ),
        ModelCandidate(
            model_id="rf_breakout_5d_v1",
            name="Breakout 5D RandomForest Classifier",
            target="label_breakout_5d",
            task_type="classification",
            algorithm="random_forest",
            score_direction="higher_better",
            make_estimator=lambda: RandomForestClassifier(
                n_estimators=120,
                max_depth=6,
                min_samples_leaf=15,
                class_weight="balanced_subsample",
                random_state=random_state,
                n_jobs=-1,
            ),
        ),
        ModelCandidate(
            model_id="ridge_rank_5d_v1",
            name="Excess Return 5D Ridge Ranker",
            target="label_excess_ret_5d",
            task_type="regression",
            algorithm="ridge",
            score_direction="higher_better",
            make_estimator=lambda: Pipeline(
                [
                    ("scaler", RobustScaler()),
                    ("reg", Ridge(alpha=10.0)),
                ]
            ),
        ),
        ModelCandidate(
            model_id="hgb_rank_5d_v1",
            name="Excess Return 5D HistGBM Ranker",
            target="label_excess_ret_5d",
            task_type="regression",
            algorithm="hist_gradient_boosting",
            score_direction="higher_better",
            make_estimator=lambda: HistGradientBoostingRegressor(
                max_depth=4,
                max_iter=120,
                learning_rate=0.05,
                min_samples_leaf=20,
                l2_regularization=2.0,
                random_state=random_state,
            ),
        ),
        ModelCandidate(
            model_id="rf_rank_5d_v1",
            name="Excess Return 5D RandomForest Ranker",
            target="label_excess_ret_5d",
            task_type="regression",
            algorithm="random_forest",
            score_direction="higher_better",
            make_estimator=lambda: RandomForestRegressor(
                n_estimators=100,
                max_depth=6,
                min_samples_leaf=15,
                random_state=random_state,
                n_jobs=-1,
            ),
        ),
        ModelCandidate(
            model_id="iforest_anomaly_v1",
            name="Market Anomaly IsolationForest",
            target="unsupervised_anomaly",
            task_type="anomaly",
            algorithm="isolation_forest",
            score_direction="lower_better",
            make_estimator=lambda: IsolationForest(
                n_estimators=100,
                max_samples=256,
                contamination=0.05,
                random_state=random_state,
            ),
        ),
    ]
