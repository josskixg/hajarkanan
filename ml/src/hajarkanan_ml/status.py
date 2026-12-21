"""Honest pipeline telemetry writer for `data/export/pipeline_status.json`."""

from __future__ import annotations

from typing import Any

import pandas as pd

from hajarkanan_ml.config import Settings
from hajarkanan_ml.storage import (
    load_curated_bars,
    read_json_if_exists,
    utc_now_iso,
    write_json_atomic,
)


def update_pipeline_status(
    settings: Settings,
    *,
    last_step: str,
    sources: list[dict[str, Any]] | None = None,
    extra_warnings: list[str] | None = None,
) -> dict[str, Any]:
    """Recompute and write `pipeline_status.json` strictly from observed artifacts."""
    settings.ensure_dirs()
    prev = read_json_if_exists(settings.pipeline_status_json) or {}

    bars = load_curated_bars(settings)
    features_df = (
        pd.read_parquet(settings.features_parquet)
        if settings.features_parquet.exists()
        else pd.DataFrame()
    )

    if not features_df.empty:
        as_of_date = str(features_df["date"].max())
        date_min = str(features_df["date"].min())
        date_max = as_of_date
        total_symbols = int(features_df["symbol"].nunique())
        latest = features_df[features_df["date"] == as_of_date]
        liquid_symbols = int(
            latest[latest["in_liquid_universe"].astype(bool)]["symbol"].nunique()
        )
        total_rows = int(len(features_df))
        liquid_rows = int(features_df["in_liquid_universe"].astype(bool).sum())
        foreign_pct = float(features_df["foreign_available"].mean() * 100.0)
        freq_pct = float(features_df["frequency_available"].mean() * 100.0)
        yahoo_est_pct = float(
            (features_df["value_source"] == "yahoo_estimate_close_x_volume").mean()
            * 100.0
        )
    elif not bars.empty:
        as_of_date = str(bars["date"].max())
        date_min = str(bars["date"].min())
        date_max = as_of_date
        total_symbols = int(bars["symbol"].nunique())
        liquid_symbols = 0
        total_rows = int(len(bars))
        liquid_rows = 0
        foreign_pct = float(bars["foreign_available"].mean() * 100.0)
        freq_pct = float(bars["frequency_available"].mean() * 100.0)
        yahoo_est_pct = float(
            (bars["value_source"] == "yahoo_estimate_close_x_volume").mean() * 100.0
        )
    else:
        as_of_date = None
        date_min = None
        date_max = None
        total_symbols = 0
        liquid_symbols = 0
        total_rows = 0
        liquid_rows = 0
        foreign_pct = 0.0
        freq_pct = 0.0
        yahoo_est_pct = 0.0

    final_sources = sources if sources is not None else prev.get("sources", [])
    warnings: list[str] = list(extra_warnings or [])

    if total_rows > 0 and foreign_pct == 0.0:
        warnings.append(
            "foreign_buy/foreign_sell unavailable (0.0%); run `fetch-idx` or import IDX Stock Summary CSV via `import-idx-csv`."
        )
    if total_rows > 0 and freq_pct == 0.0:
        warnings.append(
            "frequency unavailable (0.0%); run `fetch-idx` or import IDX Stock Summary CSV via `import-idx-csv`."
        )
    if total_rows > 0 and yahoo_est_pct > 0.0:
        warnings.append(
            f"value_idr estimated as close*volume for {yahoo_est_pct:.1f}% of rows (Yahoo Finance source lacks official IDX value)."
        )
    for src in final_sources:
        if src.get("status") == "blocked":
            warnings.append(
                f"Source `{src.get('name')}` is blocked: {src.get('detail')}"
            )

    payload = {
        "generated_at": utc_now_iso(),
        "last_step": last_step,
        "as_of_date": as_of_date,
        "date_min": date_min,
        "date_max": date_max,
        "total_symbols": total_symbols,
        "liquid_symbols": liquid_symbols,
        "total_rows": total_rows,
        "liquid_rows": liquid_rows,
        "min_median_value_idr": int(settings.min_median_value_idr),
        "liquidity_window_days": int(settings.liquidity_window_days),
        "foreign_available_pct": round(foreign_pct, 2),
        "frequency_available_pct": round(freq_pct, 2),
        "sources": final_sources,
        "warnings": warnings,
    }
    write_json_atomic(settings.pipeline_status_json, payload)
    return payload
