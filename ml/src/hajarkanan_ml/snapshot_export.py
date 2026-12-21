"""JSON snapshot and per-symbol history exporters matching CONTRACTS.md."""

from __future__ import annotations

import math
from typing import Any

import pandas as pd

from hajarkanan_ml.config import Settings
from hajarkanan_ml.storage import utc_now_iso, write_json_atomic


def _float_or_none(val: Any) -> float | None:
    if val is None:
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return round(f, 8) if math.isfinite(f) else None


def _num_or_none(val: Any) -> float | None:
    if val is None:
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def export_feature_snapshot(
    features_df: pd.DataFrame,
    settings: Settings,
    feature_names: list[str],
    *,
    snapshot_days: int | None = None,
) -> dict[str, Any]:
    """Export `data/export/feature_snapshot.json` matching CONTRACTS.md exactly."""
    settings.ensure_dirs()
    days = snapshot_days if snapshot_days is not None else settings.snapshot_days
    generated_at = utc_now_iso()

    if features_df.empty:
        payload = {
            "schema_version": 1,
            "generated_at": generated_at,
            "as_of_date": None,
            "feature_names": list(feature_names),
            "available_dates": [],
            "rows": [],
        }
        write_json_atomic(settings.feature_snapshot_json, payload)
        return payload

    all_dates = sorted(features_df["date"].astype(str).unique().tolist())
    keep_dates = sorted(all_dates[-max(1, days) :], reverse=True)
    as_of_date = keep_dates[0]

    sub = features_df[features_df["date"].isin(keep_dates)].copy()
    sub = sub.sort_values(
        ["date", "in_liquid_universe", "median_value_20d", "symbol"],
        ascending=[False, False, False, True],
    )

    rows_out: list[dict[str, Any]] = []
    for rec in sub.to_dict(orient="records"):
        feat_dict: dict[str, float | None] = {}
        feat_vec: list[float | None] = []
        for fname in feature_names:
            fv = _float_or_none(rec.get(fname))
            feat_dict[fname] = fv
            feat_vec.append(fv)

        chg = _num_or_none(rec.get("change_pct"))
        rows_out.append(
            {
                "symbol": str(rec["symbol"]),
                "date": str(rec["date"]),
                "open": _num_or_none(rec.get("open")),
                "high": _num_or_none(rec.get("high")),
                "low": _num_or_none(rec.get("low")),
                "close": _num_or_none(rec.get("close")),
                "adj_close": _num_or_none(rec.get("adj_close")),
                "change_pct": round(chg, 4) if chg is not None else 0.0,
                "volume": _num_or_none(rec.get("volume")) or 0.0,
                "value_idr": _num_or_none(rec.get("value_idr")) or 0.0,
                "median_value_20d": _num_or_none(rec.get("median_value_20d")),
                "frequency": _num_or_none(rec.get("frequency")),
                "foreign_buy": _num_or_none(rec.get("foreign_buy")),
                "foreign_sell": _num_or_none(rec.get("foreign_sell")),
                "foreign_net": _num_or_none(rec.get("foreign_net")),
                "foreign_available": bool(rec.get("foreign_available", False)),
                "frequency_available": bool(rec.get("frequency_available", False)),
                "is_suspended": bool(rec.get("is_suspended", False)),
                "in_liquid_universe": bool(rec.get("in_liquid_universe", False)),
                "features": feat_dict,
                "feature_vector": feat_vec,
            }
        )

    payload = {
        "schema_version": 1,
        "generated_at": generated_at,
        "as_of_date": as_of_date,
        "feature_names": list(feature_names),
        "available_dates": keep_dates,
        "rows": rows_out,
    }
    write_json_atomic(settings.feature_snapshot_json, payload)
    return payload


def export_stock_histories(
    features_df: pd.DataFrame,
    settings: Settings,
    *,
    max_bars_per_symbol: int = 500,
) -> int:
    """Export per-symbol `data/export/stocks/{SYMBOL}.json` files per CONTRACTS.md."""
    settings.ensure_dirs()
    if features_df.empty:
        return 0

    count = 0
    for symbol, g in features_df.groupby("symbol", sort=True):
        sym = str(symbol)
        hist = g.sort_values("date").tail(max_bars_per_symbol)
        as_of_date = str(hist["date"].iloc[-1])
        bars_out = [
            {
                "date": str(r["date"]),
                "open": _num_or_none(r.get("open")),
                "high": _num_or_none(r.get("high")),
                "low": _num_or_none(r.get("low")),
                "close": _num_or_none(r.get("close")),
                "adj_close": _num_or_none(r.get("adj_close")),
                "volume": _num_or_none(r.get("volume")) or 0.0,
                "value_idr": _num_or_none(r.get("value_idr")) or 0.0,
                "frequency": _num_or_none(r.get("frequency")),
                "foreign_buy": _num_or_none(r.get("foreign_buy")),
                "foreign_sell": _num_or_none(r.get("foreign_sell")),
                "foreign_net": _num_or_none(r.get("foreign_net")),
                "foreign_available": bool(r.get("foreign_available", False)),
                "frequency_available": bool(r.get("frequency_available", False)),
                "is_suspended": bool(r.get("is_suspended", False)),
                "in_liquid_universe": bool(r.get("in_liquid_universe", False)),
                "median_value_20d": _num_or_none(r.get("median_value_20d")),
            }
            for r in hist.to_dict(orient="records")
        ]
        payload = {
            "symbol": sym,
            "as_of_date": as_of_date,
            "bars": bars_out,
        }
        write_json_atomic(settings.stocks_export_dir / f"{sym}.json", payload, indent=None)
        count += 1
    return count
