"""Unit tests for v4 causal MTF+IDX flow features and multi-backend ONNX export parity."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from hajarkanan_ml.v4_features import (
    D1_FEATURES,
    H4_FEATURES,
    IDX_FLOW_FEATURES,
    build_v4_1h_panel,
)
from hajarkanan_ml.v4_onnx import export_v4_model_onnx, score_v4_onnx


def _synthetic_frames(corrupt_future: bool = False) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(7)
    dates = pd.date_range("2025-01-01", periods=35, freq="B").strftime("%Y-%m-%d").tolist()
    h1_rows, h4_rows, d1_rows, idx_rows = [], [], [], []
    base = 1000.0
    for i, d in enumerate(dates):
        close_d = base * (1.0 + 0.005 * i + 0.01 * np.sin(i))
        if corrupt_future and d >= "2025-02-10":
            close_d *= 5.0
        vol_d = float(1_000_000 + rng.integers(0, 200_000))
        fnet_d = float(200_000 if (i % 2 == 0) else -100_000)
        if corrupt_future and d >= "2025-02-10":
            fnet_d = -999_999.0
        d1_rows.append(
            {
                "symbol": "TEST",
                "date": d,
                "open": close_d * 0.99,
                "high": close_d * 1.01,
                "low": close_d * 0.98,
                "close": close_d,
                "volume": vol_d,
                "value_idr": close_d * vol_d,
                "foreign_buy": max(fnet_d, 0.0) + 100_000.0,
                "foreign_sell": max(-fnet_d, 0.0) + 100_000.0,
                "foreign_net": fnet_d,
                "frequency": 5000.0 + i * 10.0,
            }
        )
        idx_rows.append({"symbol": "IHSG", "date": d, "close": 5000.0 + i * 5.0})
        for hr in (9, 13):
            ts = int(pd.Timestamp(f"{d} {hr:02d}:00:00", tz="Asia/Jakarta").timestamp())
            h4_rows.append(
                {
                    "symbol": "TEST",
                    "ts_utc": ts,
                    "dt_wib": f"{d} {hr:02d}:00:00",
                    "date": d,
                    "open": close_d * 0.995,
                    "high": close_d * 1.01,
                    "low": close_d * 0.99,
                    "close": close_d,
                    "volume": vol_d / 2.0,
                    "value_idr": close_d * vol_d / 2.0,
                }
            )
        for hr in (9, 10, 11, 13, 14, 15):
            ts = int(pd.Timestamp(f"{d} {hr:02d}:00:00", tz="Asia/Jakarta").timestamp())
            h1_rows.append(
                {
                    "symbol": "TEST",
                    "ts_utc": ts,
                    "dt_wib": f"{d} {hr:02d}:00:00",
                    "date": d,
                    "open": close_d * 0.995,
                    "high": close_d * 1.01,
                    "low": close_d * 0.99,
                    "close": close_d,
                    "volume": vol_d / 6.0,
                    "value_idr": close_d * vol_d / 6.0,
                }
            )
    return pd.DataFrame(h1_rows), pd.DataFrame(h4_rows), pd.DataFrame(d1_rows), pd.DataFrame(idx_rows)


def test_v4_features_strictly_causal() -> None:
    h1_a, h4_a, d1_a, idx_a = _synthetic_frames(corrupt_future=False)
    h1_b, h4_b, d1_b, idx_b = _synthetic_frames(corrupt_future=True)
    pa, cols = build_v4_1h_panel(h1_a, h4_a, d1_a, idx_a, min_date="2025-01-01")
    pb, _ = build_v4_1h_panel(h1_b, h4_b, d1_b, idx_b, min_date="2025-01-01")

    for c in H4_FEATURES + D1_FEATURES + IDX_FLOW_FEATURES:
        assert c in cols
    early_a = pa[pa["date"] < "2025-02-10"][cols].to_numpy(dtype=np.float64)
    early_b = pb[pb["date"] < "2025-02-10"][cols].to_numpy(dtype=np.float64)
    np.testing.assert_allclose(early_a, early_b, equal_nan=True)
    assert pa["idx_fnet_ratio_1d"].notna().any()
    assert pa["d1_ma_dist_20"].notna().any()


def test_v4_onnx_export_parity_all_kinds(tmp_path: Path) -> None:
    import importlib.util

    rng = np.random.default_rng(42)
    X = rng.normal(size=(400, 8)).astype(np.float32)
    y = ((X[:, 0] + 0.5 * X[:, 1]) > 0).astype(np.int8)
    X[0, 2] = np.nan
    cols = [f"f{i}" for i in range(8)]
    kinds = ["hgb"]
    has_ot = importlib.util.find_spec("onnxmltools") is not None
    if has_ot and importlib.util.find_spec("lightgbm") is not None:
        kinds.append("lgb")
    if has_ot and importlib.util.find_spec("xgboost") is not None:
        kinds.append("xgb")

    for kind in kinds:
        meta = export_v4_model_onnx(
            model_id=f"test_{kind}",
            kind=kind,
            X_train=X,
            y_train=y,
            X_sample_raw=X[:10],
            feat_cols=cols,
            models_dir=tmp_path,
        )
        assert meta["parity_max_abs_diff"] <= 1e-4
        preds = score_v4_onnx(meta, tmp_path, X[:5])
        assert preds.shape == (5,)
        assert np.all((preds >= 0.0) & (preds <= 1.0))
