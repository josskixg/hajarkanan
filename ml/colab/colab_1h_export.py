"""ONNX export with golden-vector parity checks for the Colab 1H trainer."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import onnx
import onnxruntime as ort
from skl2onnx import convert_sklearn
from skl2onnx.common.data_types import FloatTensorType
from sklearn.pipeline import Pipeline

from colab_1h_features import FEATURE_NAMES_1H

OPSET = 15


def export_pipeline_onnx(
    model_id: str,
    pipe: Pipeline,
    X_sample: np.ndarray,
    out_dir: Path,
    task_type: str,
) -> dict[str, Any]:
    initial_type = [("float_input", FloatTensorType([None, X_sample.shape[1]]))]
    target_opset = {"": OPSET, "ai.onnx.ml": 3}
    if task_type == "classification":
        onnx_model = convert_sklearn(
            pipe,
            initial_types=initial_type,
            target_opset=target_opset,
            options={id(pipe): {"zipmap": False}},
        )
        output_kind, output_index, direction = "probability_pos", 1, "higher_better"
    elif task_type == "anomaly":
        onnx_model = convert_sklearn(
            pipe, initial_types=initial_type, target_opset=target_opset
        )
        output_kind, output_index, direction = "anomaly_score", 0, "lower_better"
    else:
        onnx_model = convert_sklearn(
            pipe, initial_types=initial_type, target_opset=target_opset
        )
        output_kind, output_index, direction = "scalar", 0, "higher_better"

    onnx.checker.check_model(onnx_model)
    onnx_path = out_dir / f"{model_id}.onnx"
    onnx_path.write_bytes(onnx_model.SerializeToString())

    sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    in_name = sess.get_inputs()[0].name
    if task_type == "classification":
        out_name = next(o.name for o in sess.get_outputs() if "prob" in o.name.lower())
        sk_preds = pipe.predict_proba(X_sample)[:, 1].astype(np.float64)
        ort_preds = sess.run([out_name], {in_name: X_sample})[0][:, 1]
    elif task_type == "anomaly":
        out_name = sess.get_outputs()[-1].name
        sk_preds = pipe.decision_function(X_sample).astype(np.float64)
        ort_preds = sess.run([out_name], {in_name: X_sample})[0].reshape(-1)
    else:
        out_name = sess.get_outputs()[0].name
        sk_preds = pipe.predict(X_sample).astype(np.float64)
        ort_preds = sess.run([out_name], {in_name: X_sample})[0].reshape(-1)
    ort_preds = np.asarray(ort_preds, dtype=np.float64)

    golden = {
        "model_id": model_id,
        "feature_names": FEATURE_NAMES_1H,
        "samples": [
            {
                "input": [round(float(v), 7) for v in X_sample[i]],
                "expected_output": float(ort_preds[i]),
            }
            for i in range(len(X_sample))
        ],
        "tolerance": 0.0001,
    }
    (out_dir / f"{model_id}.golden.json").write_text(
        json.dumps(golden, indent=2), encoding="utf-8"
    )
    return {
        "onnx_file": onnx_path.name,
        "golden_file": f"{model_id}.golden.json",
        "input_name": in_name,
        "output_name": out_name,
        "output_kind": output_kind,
        "output_index": output_index,
        "score_direction": direction,
        "max_abs_diff": float(np.max(np.abs(sk_preds - ort_preds))),
    }
