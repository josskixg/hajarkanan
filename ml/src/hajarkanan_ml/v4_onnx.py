"""ONNX exporter and parity verifier for v4 ensemble (HistGBM, LightGBM, XGBoost)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import onnx
import onnxruntime as ort
from skl2onnx import convert_sklearn
from skl2onnx.common.data_types import FloatTensorType
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline

PARITY_TOLERANCE = 1e-4


def _write_golden(
    models_dir: Path,
    model_id: str,
    feat_cols: list[str],
    x_sample: np.ndarray,
    ort_p: np.ndarray,
) -> str:
    name = f"{model_id}.golden.json"
    payload = {
        "model_id": model_id,
        "feature_names": feat_cols,
        "samples": [
            {"input": [round(float(v), 7) for v in x_sample[i]], "expected_output": float(ort_p[i])}
            for i in range(len(x_sample))
        ],
        "tolerance": PARITY_TOLERANCE,
    }
    (models_dir / name).write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return name


def export_v4_model_onnx(
    *,
    model_id: str,
    kind: str,
    X_train: np.ndarray,
    y_train: np.ndarray,
    X_sample_raw: np.ndarray,
    feat_cols: list[str],
    models_dir: Path,
) -> dict[str, Any]:
    """Fit one v4 ensemble member (hgb | lgb | xgb), export ONNX, and verify parity."""
    models_dir.mkdir(parents=True, exist_ok=True)
    imp = SimpleImputer(strategy="median").fit(X_train)
    imp_stats = imp.statistics_.astype(np.float32)
    X_tr = imp.transform(X_train).astype(np.float32)
    X_s = np.where(np.isfinite(X_sample_raw), X_sample_raw, imp_stats[None, :]).astype(np.float32)
    n_feat = len(feat_cols)

    if kind == "hgb":
        clf = HistGradientBoostingClassifier(
            max_iter=200,
            max_depth=5,
            learning_rate=0.04,
            min_samples_leaf=60,
            l2_regularization=3.0,
            random_state=42,
        )
        pipe = Pipeline([("imp", SimpleImputer(strategy="median")), ("clf", clf)])
        pipe.fit(X_train, y_train)
        imp_stats = pipe.named_steps["imp"].statistics_.astype(np.float32)
        X_s = np.where(np.isfinite(X_sample_raw), X_sample_raw, imp_stats[None, :]).astype(np.float32)
        onnx_model = convert_sklearn(
            pipe,
            initial_types=[("float_input", FloatTensorType([None, n_feat]))],
            target_opset={"": 15, "ai.onnx.ml": 3},
            options={id(pipe): {"zipmap": False}},
        )
        ref_probs = pipe.predict_proba(X_s)[:, 1].astype(np.float64)
    elif kind == "lgb":
        from lightgbm import LGBMClassifier
        from onnxmltools.convert import convert_lightgbm
        from onnxmltools.convert.common.data_types import FloatTensorType as OnnxFloat

        clf = LGBMClassifier(
            n_estimators=220,
            num_leaves=31,
            min_child_samples=80,
            learning_rate=0.04,
            subsample=0.8,
            subsample_freq=1,
            colsample_bytree=0.8,
            reg_lambda=3.0,
            n_jobs=1,
            verbose=-1,
            random_state=42,
        )
        clf.fit(X_tr, y_train)
        onnx_model = convert_lightgbm(
            clf,
            initial_types=[("float_input", OnnxFloat([None, n_feat]))],
            target_opset=15,
            zipmap=False,
        )
        ref_probs = clf.predict_proba(X_s)[:, 1].astype(np.float64)
    elif kind == "xgb":
        from onnxmltools.convert import convert_xgboost
        from onnxmltools.convert.common.data_types import FloatTensorType as OnnxFloat
        from xgboost import XGBClassifier

        clf = XGBClassifier(
            n_estimators=220,
            max_depth=5,
            learning_rate=0.04,
            subsample=0.8,
            colsample_bytree=0.8,
            min_child_weight=60,
            reg_lambda=3.0,
            tree_method="hist",
            eval_metric="logloss",
            n_jobs=1,
            random_state=42,
        )
        clf.fit(X_tr, y_train)
        onnx_model = convert_xgboost(
            clf,
            initial_types=[("float_input", OnnxFloat([None, n_feat]))],
            target_opset=15,
        )
        ref_probs = clf.predict_proba(X_s)[:, 1].astype(np.float64)
    else:
        raise ValueError(f"Unsupported model kind: {kind}")

    onnx.checker.check_model(onnx_model)
    out_path = models_dir / f"{model_id}.onnx"
    out_path.write_bytes(onnx_model.SerializeToString())

    sess = ort.InferenceSession(str(out_path), providers=["CPUExecutionProvider"])
    in_name = sess.get_inputs()[0].name
    out_name = next(o.name for o in sess.get_outputs() if "prob" in o.name.lower())
    ort_probs = np.asarray(sess.run([out_name], {in_name: X_s})[0][:, 1], dtype=np.float64)
    max_diff = float(np.max(np.abs(ref_probs - ort_probs)))
    if max_diff > PARITY_TOLERANCE:
        raise RuntimeError(f"ONNX parity failed for {model_id}: max_diff={max_diff:.2e}")

    golden_file = _write_golden(models_dir, model_id, feat_cols, X_s, ort_probs)
    return {
        "id": model_id,
        "kind": kind,
        "onnx_file": out_path.name,
        "golden_file": golden_file,
        "input_name": in_name,
        "output_name": out_name,
        "output_index": 1,
        "feature_names": feat_cols,
        "impute_values": [float(round(float(v), 8)) for v in imp_stats],
        "parity_max_abs_diff": max_diff,
        "size_bytes": out_path.stat().st_size,
        "trained_at": datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def score_v4_onnx(meta: dict[str, Any], models_dir: Path, X_raw: np.ndarray) -> np.ndarray:
    """Run CPU ONNX inference with stored median imputation values."""
    imp = np.asarray(meta["impute_values"], dtype=np.float32)
    clean = np.where(np.isfinite(X_raw), X_raw, imp[None, :]).astype(np.float32)
    sess = ort.InferenceSession(str(models_dir / meta["onnx_file"]), providers=["CPUExecutionProvider"])
    out = sess.run([meta["output_name"]], {meta["input_name"]: clean})[0]
    return np.asarray(out[:, meta.get("output_index", 1)], dtype=np.float64)
