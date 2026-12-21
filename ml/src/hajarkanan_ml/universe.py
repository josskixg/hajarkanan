"""Point-in-time liquid universe computation for BEI/IDX equities.

Zero lookahead guarantee:
At any trading date `t`, `median_value_20d` is computed strictly from bars on
dates `<= t` (the trailing `window` trading days ending at `t` inclusive,
appropriate for EOD screening after market close).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from hajarkanan_ml.idx_rules import is_regular_equity_symbol


def compute_point_in_time_universe(
    bars: pd.DataFrame,
    *,
    min_median_value_idr: float = 1_000_000_000.0,
    window_days: int = 20,
    min_history_days: int | None = None,
) -> pd.DataFrame:
    """Annotate daily bars with point-in-time liquidity metrics and eligibility flags.

    Adds columns:
    - `is_regular_equity`: bool
    - `median_value_20d`: trailing median IDR transaction value (name kept per contract;
      window length is `window_days`, default 20)
    - `in_liquid_universe`: bool
    """
    if bars.empty:
        out = bars.copy()
        out["is_regular_equity"] = pd.Series(dtype=bool)
        out["median_value_20d"] = pd.Series(dtype=float)
        out["in_liquid_universe"] = pd.Series(dtype=bool)
        return out

    if window_days < 1:
        raise ValueError(f"window_days must be >= 1, got {window_days}")
    min_periods = window_days if min_history_days is None else max(1, min(min_history_days, window_days))

    out = bars.sort_values(["symbol", "date"]).reset_index(drop=True).copy()

    # Check regular equity ticker once per unique symbol.
    unique_syms = out["symbol"].unique()
    equity_map = {sym: is_regular_equity_symbol(str(sym)) for sym in unique_syms}
    out["is_regular_equity"] = out["symbol"].map(equity_map).astype(bool)

    # Strictly backward-looking rolling median per symbol.
    # For suspended/zero-volume days, treat effective value as 0.0 inside the rolling
    # median so chronic suspensions naturally drop out of the liquid universe.
    eff_value = out["value_idr"].where(out["value_idr"].notna() & (out["value_idr"] >= 0), 0.0)
    eff_value = np.where(out["is_suspended"].astype(bool), 0.0, eff_value)
    out["_eff_value"] = eff_value

    out["median_value_20d"] = (
        out.groupby("symbol", sort=False)["_eff_value"]
        .transform(lambda s: s.rolling(window=window_days, min_periods=min_periods).median())
    )
    out = out.drop(columns=["_eff_value"])

    out["in_liquid_universe"] = (
        out["is_regular_equity"]
        & (~out["is_suspended"].astype(bool))
        & (out["volume"].fillna(0.0) > 0.0)
        & (out["close"].fillna(0.0) > 0.0)
        & (out["median_value_20d"].fillna(-1.0) >= float(min_median_value_idr))
    )
    return out


def extract_latest_universe(annotated_bars: pd.DataFrame) -> pd.DataFrame:
    """Return latest-date snapshot table suitable for `universe_latest.parquet`."""
    if annotated_bars.empty:
        return annotated_bars.copy()
    as_of_date = annotated_bars["date"].max()
    latest = annotated_bars[annotated_bars["date"] == as_of_date].copy()
    cols = [
        c
        for c in (
            "symbol",
            "date",
            "close",
            "adj_close",
            "volume",
            "value_idr",
            "median_value_20d",
            "foreign_available",
            "frequency_available",
            "is_suspended",
            "is_regular_equity",
            "in_liquid_universe",
        )
        if c in latest.columns
    ]
    return latest[cols].sort_values(["in_liquid_universe", "median_value_20d"], ascending=[False, False]).reset_index(drop=True)
