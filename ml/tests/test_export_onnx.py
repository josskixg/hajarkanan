"""Tests for ONNX export parity across classification, regression, and anomaly models."""

import json
from pathlib import Path

import numpy as np
import onnxruntime as ort
from sklearn.ensemble import HistGradientBoostingClassifier, IsolationForest
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from hajarkanan_ml.export_onnx import ExportSpec, export_model_to_onnx


def _check_ort_golden(model_dir: Path, entry: dict, tol: float = 1e-4) -> None:
    onnx_path = model_dir / entry["onnx_file"]
    golden_path = model_dir / entry["golden_file"]
    assert onnx_path.exists()
    assert golden_path.exists()

    golden = json.loads(golden_path.read_text(encoding="utf-8"))
    sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    in_name = entry["input_name"]
    out_name = entry["output_name"]
    out_idx = entry["output_index"]

    for sample in golden["samples"]:
        x = np.asarray([sample["input"]], dtype=np.float32)
        raw = np.asarray(sess.run([out_name], {in_name: x})[0])
        val = float(raw[0, out_idx]) if raw.ndim == 2 else float(raw[0])
        assert abs(val - sample["expected_output"]) < tol


def test_export_classifier_regressor_anomaly_parity(tmp_path: Path) -> None:
    rng = np.random.default_rng(123)
    X = rng.normal(0.0, 1.0, size=(200, 6)).astype(np.float32)
    y_cls = (X[:, 0] + 0.5 * X[:, 1] > 0).astype(int)
    y_reg = (0.3 * X[:, 0] - 0.2 * X[:, 2] + rng.normal(0, 0.05, size=200)).astype(np.float64)
    fnames = [f"f{i}" for i in range(6)]
    imp = [0.0] * 6

    clf = Pipeline([("s", StandardScaler()), ("c", LogisticRegression())]).fit(X, y_cls)
    entry_clf, diff_clf = export_model_to_onnx(
        ExportSpec(
            model_id="test_lr",
            name="Test LR",
            target="label_breakout_5d",
            task_type="classification",
            algorithm="logistic_regression",
            version="1",
            trained_at="2026-12-20T00:00:00Z",
            estimator=clf,
            feature_names=fnames,
            impute_values=imp,
            score_direction="higher_better",
            metrics={"auc": 0.9},
            sample_X=X[:25],
        ),
        tmp_path,
        n_golden=25,
    )
    assert diff_clf < 1e-4
    _check_ort_golden(tmp_path, entry_clf)

    hgb = HistGradientBoostingClassifier(max_depth=3, max_iter=20, random_state=42).fit(X, y_cls)
    entry_hgb, diff_hgb = export_model_to_onnx(
        ExportSpec(
            model_id="test_hgb",
            name="Test HGB",
            target="label_breakout_5d",
            task_type="classification",
            algorithm="hist_gradient_boosting",
            version="1",
            trained_at="2026-12-20T00:00:00Z",
            estimator=hgb,
            feature_names=fnames,
            impute_values=imp,
            score_direction="higher_better",
            metrics={"auc": 0.9},
            sample_X=X[:25],
        ),
        tmp_path,
        n_golden=25,
    )
    assert diff_hgb < 1e-4
    _check_ort_golden(tmp_path, entry_hgb)

    reg = Ridge(alpha=1.0).fit(X, y_reg)
    entry_reg, diff_reg = export_model_to_onnx(
        ExportSpec(
            model_id="test_ridge",
            name="Test Ridge",
            target="label_excess_ret_5d",
            task_type="regression",
            algorithm="ridge",
            version="1",
            trained_at="2026-12-20T00:00:00Z",
            estimator=reg,
            feature_names=fnames,
            impute_values=imp,
            score_direction="higher_better",
            metrics={"ic": 0.2},
            sample_X=X[:25],
        ),
        tmp_path,
        n_golden=25,
    )
    assert diff_reg < 1e-4
    _check_ort_golden(tmp_path, entry_reg)

    iso = IsolationForest(n_estimators=20, random_state=42).fit(X)
    entry_iso, diff_iso = export_model_to_onnx(
        ExportSpec(
            model_id="test_iforest",
            name="Test IsolationForest",
            target="unsupervised_anomaly",
            task_type="anomaly",
            algorithm="isolation_forest",
            version="1",
            trained_at="2026-12-20T00:00:00Z",
            estimator=iso,
            feature_names=fnames,
            impute_values=imp,
            score_direction="lower_better",
            metrics={"anomaly_rate": 0.05},
            sample_X=X[:25],
        ),
        tmp_path,
        n_golden=25,
    )
    assert diff_iso < 1e-4
    _check_ort_golden(tmp_path, entry_iso)
