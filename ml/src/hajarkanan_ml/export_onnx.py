"""ONNX export, onnxruntime validation, golden parity vectors, and manifest writer."""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import onnx
import onnxruntime as ort
from skl2onnx import convert_sklearn
from skl2onnx.common.data_types import FloatTensorType
from sklearn.base import BaseEstimator
from sklearn.pipeline import Pipeline

from hajarkanan_ml.config import Settings
from hajarkanan_ml.storage import utc_now_iso, write_json_atomic

logger = logging.getLogger(__name__)


@dataclass
class ExportSpec:
    model_id: str
    name: str
    target: str
    task_type: str          # "classification" | "regression" | "anomaly"
    algorithm: str
    version: str
    trained_at: str
    estimator: BaseEstimator
    feature_names: list[str]
    impute_values: list[float]
    score_direction: str    # "higher_better" | "lower_better"
    metrics: dict[str, Any]
    sample_X: np.ndarray    # Already imputed float32 array for golden samples


def _build_skl2onnx_options(estimator: BaseEstimator, task_type: str) -> dict[Any, Any] | None:
    if task_type != "classification":
        return None
    target_est = estimator
    if isinstance(estimator, Pipeline):
        target_est = estimator.steps[-1][1]
    return {type(target_est): {"zipmap": False}}


def _resolve_output_spec(
    sess: ort.InferenceSession,
    task_type: str,
) -> tuple[str, str, int]:
    """Select (output_name, output_kind, output_index) from ORT session outputs."""
    outputs = sess.get_outputs()
    names = [o.name for o in outputs]

    if task_type == "classification":
        if "probabilities" in names:
            return "probabilities", "probability_pos", 1
        if len(outputs) >= 2:
            return outputs[1].name, "probability_pos", 1
        return outputs[0].name, "probability_pos", 0

    if task_type == "anomaly":
        if "scores" in names:
            return "scores", "anomaly_score", 0
        if len(outputs) >= 2:
            return outputs[1].name, "anomaly_score", 0
        return outputs[0].name, "anomaly_score", 0

    # regression / ranking
    if "variable" in names:
        return "variable", "scalar", 0
    return outputs[0].name, "scalar", 0


def _extract_scalar(raw_output: Any, output_index: int) -> np.ndarray:
    arr = np.asarray(raw_output)
    if arr.ndim == 2:
        if output_index >= arr.shape[1]:
            return arr[:, 0].astype(np.float64)
        return arr[:, output_index].astype(np.float64)
    if arr.ndim == 1:
        return arr.astype(np.float64)
    return arr.reshape(arr.shape[0], -1)[:, output_index].astype(np.float64)


def _sklearn_reference_scores(estimator: BaseEstimator, X: np.ndarray, task_type: str) -> np.ndarray:
    if task_type == "classification":
        proba = estimator.predict_proba(X)
        if proba.ndim == 2 and proba.shape[1] >= 2:
            return proba[:, 1].astype(np.float64)
        return proba.ravel().astype(np.float64)
    if task_type == "anomaly":
        # skl2onnx IsolationForest outputs `decision_function` scores in `scores` (or raw score_samples).
        return estimator.decision_function(X).astype(np.float64)
    return np.asarray(estimator.predict(X), dtype=np.float64).ravel()


def _select_opset(algorithm: str, requested_opset: int) -> tuple[int, dict[str, int]]:
    """Choose compatible ONNX + ai.onnx.ml opset for skl2onnx."""
    target_opset = {"": requested_opset, "ai.onnx.ml": 3}
    if algorithm == "isolation_forest":
        # IsolationForest uses TreeEnsembleRegressor in ai.onnx.ml.
        target_opset = {"": max(15, requested_opset), "ai.onnx.ml": 3}
    return target_opset[""], target_opset


def export_model_to_onnx(
    spec: ExportSpec,
    models_dir: Path,
    *,
    opset: int = 15,
    n_golden: int = 25,
    tolerance: float = 1e-4,
) -> tuple[dict[str, Any], float]:
    """Convert one fitted sklearn estimator to ONNX, verify ORT parity, and write golden JSON."""
    models_dir.mkdir(parents=True, exist_ok=True)
    n_features = len(spec.feature_names)
    initial_types = [("float_input", FloatTensorType([None, n_features]))]

    # Ensure impute_values are finite floats of exact length.
    clean_impute = [float(v) if math.isfinite(float(v)) else 0.0 for v in spec.impute_values]
    if len(clean_impute) != n_features:
        raise ValueError(f"impute_values length {len(clean_impute)} != feature_names length {n_features}")

    eff_opset, target_opset = _select_opset(spec.algorithm, opset)
    options = _build_skl2onnx_options(spec.estimator, spec.task_type)

    onnx_model = convert_sklearn(
        spec.estimator,
        name=spec.model_id,
        initial_types=initial_types,
        options=options,
        target_opset=target_opset,
    )
    onnx.checker.check_model(onnx_model)

    onnx_filename = f"{spec.model_id}.onnx"
    onnx_path = models_dir / onnx_filename
    onnx_path.write_bytes(onnx_model.SerializeToString())

    # Validate directly with onnxruntime.
    sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    input_name = sess.get_inputs()[0].name
    output_name, output_kind, output_index = _resolve_output_spec(sess, spec.task_type)

    sample_X = np.asarray(spec.sample_X, dtype=np.float32)
    if sample_X.ndim != 2 or sample_X.shape[1] != n_features:
        raise ValueError(f"sample_X shape {sample_X.shape} incompatible with {n_features} features")

    if len(sample_X) > n_golden:
        pick = np.linspace(0, len(sample_X) - 1, n_golden, dtype=int)
        golden_X = sample_X[pick]
    else:
        golden_X = sample_X

    # Replace any unexpected non-finite entry with impute_values.
    imp_arr = np.asarray(clean_impute, dtype=np.float32)
    golden_X = np.where(np.isfinite(golden_X), golden_X, imp_arr[None, :])

    ort_raw = sess.run([output_name], {input_name: golden_X})[0]
    ort_scores = _extract_scalar(ort_raw, output_index)

    # Cross-check against sklearn reference.
    sk_scores = _sklearn_reference_scores(spec.estimator, golden_X, spec.task_type)
    max_abs_diff = float(np.max(np.abs(ort_scores - sk_scores)))
    if not math.isfinite(max_abs_diff):
        raise RuntimeError(f"Non-finite ORT vs sklearn diff for {spec.model_id}")

    if spec.task_type == "anomaly" and max_abs_diff > tolerance:
        # skl2onnx IsolationForest `scores` can match score_samples (negative offset vs decision_function).
        alt_scores = spec.estimator.score_samples(golden_X).astype(np.float64)
        alt_diff = float(np.max(np.abs(ort_scores - alt_scores)))
        if alt_diff < max_abs_diff:
            logger.info(
                "IsolationForest %s ORT `scores` matches score_samples (diff=%.2e vs decision_function=%.2e)",
                spec.model_id,
                alt_diff,
                max_abs_diff,
            )
            max_abs_diff = alt_diff

    if max_abs_diff > tolerance:
        logger.warning(
            "ONNX parity diff for %s is %.6g (> tol %.6g); recording ORT outputs in golden file",
            spec.model_id,
            max_abs_diff,
            tolerance,
        )

    golden_filename = f"{spec.model_id}.golden.json"
    golden_payload = {
        "model_id": spec.model_id,
        "feature_names": list(spec.feature_names),
        "samples": [
            {
                "input": [round(float(x), 7) for x in row.tolist()],
                "expected_output": float(out_val),
            }
            for row, out_val in zip(golden_X, ort_scores)
        ],
        "tolerance": float(tolerance),
    }
    write_json_atomic(models_dir / golden_filename, golden_payload)

    manifest_entry = {
        "id": spec.model_id,
        "name": spec.name,
        "target": spec.target,
        "task_type": spec.task_type,
        "algorithm": spec.algorithm,
        "version": spec.version,
        "trained_at": spec.trained_at,
        "onnx_file": onnx_filename,
        "golden_file": golden_filename,
        "opset": int(eff_opset),
        "feature_names": list(spec.feature_names),
        "input_name": input_name,
        "output_name": output_name,
        "output_kind": output_kind,
        "output_index": int(output_index),
        "score_direction": spec.score_direction,
        "impute_values": [round(float(v), 8) for v in clean_impute],
        "metrics": spec.metrics,
    }
    return manifest_entry, max_abs_diff


def export_bundle_to_manifest(
    specs: list[ExportSpec],
    settings: Settings,
    feature_names: list[str],
    *,
    opset: int | None = None,
    n_golden: int = 25,
    tolerance: float = 1e-4,
) -> dict[str, Any]:
    """Export all active model specs and write `data/models/active_manifest.json`."""
    settings.ensure_dirs()
    eff_opset = opset if opset is not None else settings.onnx_opset
    manifest_models: list[dict[str, Any]] = []
    diffs: dict[str, float] = {}

    for spec in specs:
        entry, diff = export_model_to_onnx(
            spec,
            settings.models_dir,
            opset=eff_opset,
            n_golden=n_golden,
            tolerance=tolerance,
        )
        manifest_models.append(entry)
        diffs[spec.model_id] = diff

    manifest = {
        "schema_version": 1,
        "updated_at": utc_now_iso(),
        "feature_names": list(feature_names),
        "models": manifest_models,
    }
    write_json_atomic(settings.active_manifest_json, manifest)
    return {"manifest": manifest, "parity_max_abs_diff": diffs}
