"""Unit tests verifying strict causality for BSJP (15:00 cutoff) and BPJS (09:00 cutoff)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from hajarkanan_ml.bsjp_bpjs_features import (
    build_bpjs_panel,
    build_bsjp_panel,
    compute_causal_fca_flag,
)


def _synth_idx(corrupt_bsjp_after_15: bool = False, corrupt_bpjs_after_09: bool = False) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    dates = pd.date_range("2025-01-01", periods=30, freq="B").strftime("%Y-%m-%d").tolist()
    h1, d1, idx = [], [], []
    for i, d in enumerate(dates):
        base = 1000.0 + i * 5.0
        vol_d = 1_000_000.0 + i * 10_000.0
        d1.append(
            {
                "symbol": "AAA",
                "date": d,
                "open": base,
                "high": base + 20.0,
                "low": base - 10.0,
                "close": base + 10.0,
                "volume": vol_d,
                "value_idr": (base + 10.0) * vol_d,
                "foreign_buy": 200_000.0,
                "foreign_sell": 150_000.0,
                "foreign_net": 50_000.0,
                "frequency": 3000.0,
            }
        )
        idx.append({"symbol": "IHSG", "date": d, "close": 5000.0 + i * 4.0})
        for hr in (9, 10, 11, 13, 14, 15, 16):
            p = base + hr * 0.5
            if corrupt_bsjp_after_15 and d == dates[20] and hr == 16:
                p *= 3.0
            if corrupt_bsjp_after_15 and d > dates[20]:
                p *= 3.0
            if corrupt_bpjs_after_09 and d == dates[20] and hr >= 10:
                p *= 3.0
            if corrupt_bpjs_after_09 and d > dates[20]:
                p *= 3.0
            ts = int(pd.Timestamp(f"{d} {hr:02d}:00:00", tz="Asia/Jakarta").timestamp())
            h1.append(
                {
                    "symbol": "AAA",
                    "ts_utc": ts,
                    "dt_wib": f"{d} {hr:02d}:00:00",
                    "date": d,
                    "open": p,
                    "high": p + 5.0,
                    "low": p - 5.0,
                    "close": p + 1.0,
                    "volume": vol_d / 7.0,
                    "value_idr": p * vol_d / 7.0,
                }
            )
    return pd.DataFrame(h1), pd.DataFrame(d1), pd.DataFrame(idx)


def test_bsjp_features_blind_to_16_and_next_day() -> None:
    h1_a, d1_a, idx_a = _synth_idx(corrupt_bsjp_after_15=False)
    h1_b, d1_b, idx_b = _synth_idx(corrupt_bsjp_after_15=True)
    pa, cols = build_bsjp_panel(h1_a, d1_a, idx_a, min_date="2025-01-01")
    pb, _ = build_bsjp_panel(h1_b, d1_b, idx_b, min_date="2025-01-01")
    cut = sorted(pa["date"].unique())[20]
    va = pa[pa["date"] <= cut][cols].to_numpy(dtype=np.float64)
    vb = pb[pb["date"] <= cut][cols].to_numpy(dtype=np.float64)
    np.testing.assert_allclose(va, vb, equal_nan=True)
    assert pa["bsjp_idx_ret_09"].notna().any()
    assert pa["idx_fnet_ratio_1d"].notna().any()


def test_bpjs_features_blind_to_10_onwards() -> None:
    h1_a, d1_a, idx_a = _synth_idx(corrupt_bpjs_after_09=False)
    h1_b, d1_b, idx_b = _synth_idx(corrupt_bpjs_after_09=True)
    pa, cols = build_bpjs_panel(h1_a, d1_a, idx_a, min_date="2025-01-01")
    pb, _ = build_bpjs_panel(h1_b, d1_b, idx_b, min_date="2025-01-01")
    cut = sorted(pa["date"].unique())[20]
    va = pa[pa["date"] <= cut][cols].to_numpy(dtype=np.float64)
    vb = pb[pb["date"] <= cut][cols].to_numpy(dtype=np.float64)
    np.testing.assert_allclose(va, vb, equal_nan=True)
    assert pa["bpjs_ret_16"].notna().any()
    assert pa["idx_freq_ratio_20d"].notna().any()


def test_causal_fca_detector_catches_10pct_and_spares_regular() -> None:
    dates = pd.date_range("2025-02-01", periods=6, freq="B").strftime("%Y-%m-%d").tolist()
    rows = []
    # FCA stock: consecutive +10% high==close
    p = 100.0
    for d in dates:
        p = round(p * 1.10, 2)
        rows.append({"symbol": "FCA1", "date": d, "high": p, "low": p * 0.95, "close": p, "volume": 1000.0})
    # Regular stock: +15% breakout move
    q = 100.0
    for i, d in enumerate(dates):
        q = round(q * (1.15 if i == 2 else 1.01), 2)
        rows.append({"symbol": "REG1", "date": d, "high": q, "low": q * 0.96, "close": q, "volume": 1000.0})
    out = compute_causal_fca_flag(pd.DataFrame(rows))
    fca = out[out["symbol"] == "FCA1"].sort_values("date")["is_fca_causal"].tolist()
    reg = out[out["symbol"] == "REG1"].sort_values("date")["is_fca_causal"].tolist()
    # Early days must NOT peek ahead; after 2 prior +10% hits (day index 3+), FCA is flagged.
    assert fca[0] is False
    assert fca[1] is False
    assert fca[2] is False
    assert fca[3] is True
    assert fca[-1] is True
    assert not any(reg)


def test_fca_carry_forward_when_bars_daily_lags_one_day() -> None:
    h1_a, d1_a, idx_a = _synth_idx()
    # Build FCA history ending 1 business day BEFORE last bars_1h date.
    dates_d1 = sorted(d1_a["date"].unique())[:-1]
    fca_rows = []
    p = 100.0
    for d in dates_d1:
        p = round(p * 1.10, 2)
        fca_rows.append(
            {
                "symbol": "AAA",
                "date": d,
                "open": p * 0.96,
                "high": p,
                "low": p * 0.95,
                "close": p,
                "volume": 1_000_000.0,
                "value_idr": p * 1_000_000.0,
                "foreign_buy": 100_000.0,
                "foreign_sell": 50_000.0,
                "foreign_net": 50_000.0,
                "frequency": 2000.0,
            }
        )
    panel, _ = build_bsjp_panel(h1_a, pd.DataFrame(fca_rows), idx_a, min_date="2025-01-01")
    last_row = panel.sort_values("date").iloc[-1]
    assert last_row["date"] > dates_d1[-1]
    assert bool(last_row["is_fca_causal"]) is True
    assert bool(last_row["exec_ok"]) is False
    assert last_row["d1_src_date"] == dates_d1[-1]
