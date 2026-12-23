"""Model candidate registry for the standalone Colab 1H trainer."""

from __future__ import annotations

from typing import Any

from colab_1h_calibrate import optional_extra_classifiers
from sklearn.ensemble import (
    ExtraTreesClassifier,
    HistGradientBoostingClassifier,
    HistGradientBoostingRegressor,
    RandomForestClassifier,
)
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler


def make_1h_candidates(
    use_extra_libs: bool = False,
) -> list[tuple[str, str, str, str, Any]]:
    """Return classification and regression sklearn pipelines (+ optional LGBM/XGB)."""
    cands: list[tuple[str, str, str, str, Any]] = [
        (
            "hgb_1h_brk_v1",
            "1H Breakout HistGBM",
            "classification",
            "hist_gbm",
            Pipeline(
                [
                    ("imp", SimpleImputer(strategy="median")),
                    (
                        "clf",
                        HistGradientBoostingClassifier(
                            max_iter=350,
                            max_depth=5,
                            learning_rate=0.035,
                            min_samples_leaf=40,
                            l2_regularization=2.0,
                            random_state=42,
                        ),
                    ),
                ]
            ),
        ),
        (
            "rf_1h_brk_v1",
            "1H Breakout RandomForest",
            "classification",
            "random_forest",
            Pipeline(
                [
                    ("imp", SimpleImputer(strategy="median")),
                    (
                        "clf",
                        RandomForestClassifier(
                            n_estimators=250,
                            max_depth=12,
                            min_samples_leaf=30,
                            max_features="sqrt",
                            n_jobs=-1,
                            random_state=42,
                        ),
                    ),
                ]
            ),
        ),
        (
            "et_1h_brk_v1",
            "1H Breakout ExtraTrees",
            "classification",
            "extra_trees",
            Pipeline(
                [
                    ("imp", SimpleImputer(strategy="median")),
                    (
                        "clf",
                        ExtraTreesClassifier(
                            n_estimators=250,
                            max_depth=14,
                            min_samples_leaf=25,
                            max_features="sqrt",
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
                    ("imp", SimpleImputer(strategy="median")),
                    ("sc", StandardScaler()),
                    ("clf", LogisticRegression(max_iter=500, C=0.3)),
                ]
            ),
        ),
        (
            "hgb_1h_rank_v1",
            "1H Excess Return HistGBM",
            "regression",
            "hist_gbm",
            Pipeline(
                [
                    ("imp", SimpleImputer(strategy="median")),
                    (
                        "reg",
                        HistGradientBoostingRegressor(
                            max_iter=350,
                            max_depth=5,
                            learning_rate=0.035,
                            min_samples_leaf=40,
                            l2_regularization=2.0,
                            random_state=42,
                        ),
                    ),
                ]
            ),
        ),
        (
            "ridge_1h_rank_v1",
            "1H Excess Return Ridge",
            "regression",
            "ridge",
            Pipeline(
                [
                    ("imp", SimpleImputer(strategy="median")),
                    ("sc", StandardScaler()),
                    ("reg", Ridge(alpha=50.0)),
                ]
            ),
        ),
    ]
    if use_extra_libs:
        cands.extend(optional_extra_classifiers(random_state=42))
    return cands
