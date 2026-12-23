"""Purged CV splits, accuracy/precision diagnostics, and gated BEI top-k simulator."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import (
    average_precision_score,
    balanced_accuracy_score,
    brier_score_loss,
    roc_auc_score,
)

BUY_FEE = 0.0015
SELL_FEE = 0.0025
SLIPPAGE = 0.001
CAPITAL_IDR = 1_000_000_000.0
MAX_PARTICIPATION = 0.10
ROUND_TRIP_COST = BUY_FEE + SELL_FEE + 2 * SLIPPAGE

DEFAULT_THRESHOLDS = (0.50, 0.55, 0.60, 0.65, 0.70, 0.75, 0.80)


def _ara_limit_pct(prev_close: float) -> float:
    if prev_close <= 200.0:
        return 0.35
    if prev_close <= 5000.0:
        return 0.25
    return 0.20


def purged_splits(
    unique_ts: np.ndarray, n_folds: int, purge: int, embargo: int
) -> list[tuple[np.ndarray, np.ndarray]]:
    n = len(unique_ts)
    min_train = max(int(n * 0.40), purge + embargo + 20)
    fold_len = (n - min_train) // n_folds
    if fold_len < 10:
        raise ValueError(f"Not enough timestamps ({n}) for {n_folds} purged folds.")
    splits = []
    for k in range(n_folds):
        t_start = min_train + k * fold_len
        t_end = n if k == n_folds - 1 else t_start + fold_len
        train_end = t_start - purge - embargo
        if train_end <= 10:
            continue
        splits.append((unique_ts[:train_end], unique_ts[t_start:t_end]))
    return splits


def compute_classification_report(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    *,
    thresholds: tuple[float, ...] = DEFAULT_THRESHOLDS,
    target_precision: float = 0.80,
    min_signals: int = 25,
) -> dict[str, Any]:
    """Compute honest accuracy, baseline, calibration, and precision-vs-coverage metrics."""
    mask = np.isfinite(y_true) & np.isfinite(y_prob)
    yt = y_true[mask].astype(int)
    yp = np.clip(y_prob[mask].astype(float), 0.0, 1.0)
    n = len(yt)
    if n == 0 or len(np.unique(yt)) < 2:
        return {
            "n_samples": int(n),
            "base_rate": float(np.mean(yt)) if n else 0.0,
            "majority_baseline_acc": 0.0,
            "roc_auc": 0.5,
            "pr_auc": 0.0,
            "brier": 0.25,
            "acc_050": 0.0,
            "balanced_acc_050": 0.5,
            "threshold_table": [],
            "best_thr_target": None,
            "best_thr_target_precision": None,
            "best_thr_target_coverage": 0.0,
        }

    base_rate = float(np.mean(yt))
    maj_acc = max(base_rate, 1.0 - base_rate)
    preds_050 = (yp >= 0.50).astype(int)
    table = []
    best_thr = None
    best_prec = None
    best_cov = 0.0
    total_pos = int(np.sum(yt == 1))

    for thr in thresholds:
        sel = yp >= thr
        cnt = int(np.sum(sel))
        if cnt == 0:
            table.append({"threshold": thr, "signals": 0, "coverage": 0.0, "precision": None, "recall": 0.0})
            continue
        tp = int(np.sum((yt == 1) & sel))
        prec = float(tp / cnt)
        rec = float(tp / total_pos) if total_pos > 0 else 0.0
        cov = float(cnt / n)
        table.append(
            {
                "threshold": round(float(thr), 2),
                "signals": cnt,
                "coverage": round(cov, 5),
                "precision": round(prec, 4),
                "recall": round(rec, 4),
            }
        )
        if best_thr is None and cnt >= min_signals and prec >= target_precision:
            best_thr = round(float(thr), 2)
            best_prec = round(prec, 4)
            best_cov = round(cov, 5)

    return {
        "n_samples": int(n),
        "base_rate": round(base_rate, 4),
        "majority_baseline_acc": round(maj_acc, 4),
        "roc_auc": round(float(roc_auc_score(yt, yp)), 4),
        "pr_auc": round(float(average_precision_score(yt, yp)), 4),
        "brier": round(float(brier_score_loss(yt, yp)), 4),
        "acc_050": round(float(np.mean(preds_050 == yt)), 4),
        "balanced_acc_050": round(float(balanced_accuracy_score(yt, preds_050)), 4),
        "threshold_table": table,
        "best_thr_target": best_thr,
        "best_thr_target_precision": best_prec,
        "best_thr_target_coverage": best_cov,
    }


def simulate_topk_fee_adjusted(
    df_oos: pd.DataFrame,
    score_col: str,
    horizon: int,
    top_k: int = 5,
    capital: float = CAPITAL_IDR,
    participation: float = MAX_PARTICIPATION,
    *,
    min_score: float | None = None,
    breadth_min: float | None = None,
    filter_ara: bool = True,
    ret_col: str = "sim_ret",
    label_col: str | None = None,
) -> dict[str, Any]:
    """Fixed-capital, non-overlapping top-k simulation with optional confidence/regime/ARA gates."""
    empty = {
        "total_return": 0.0,
        "sharpe": 0.0,
        "max_drawdown": 0.0,
        "win_rate": 0.0,
        "trades": 0,
        "avg_exposure": 0.0,
        "skipped_ara": 0,
        "skipped_regime": 0,
        "precision_traded": None,
    }
    if df_oos.empty:
        return empty
    use_ret_col = ret_col if ret_col in df_oos.columns else "fwd_exec_ret"
    ts_list = np.sort(df_oos["ts_utc"].unique())[:: max(1, horizon)]
    sub = df_oos[df_oos["ts_utc"].isin(ts_list)].dropna(subset=[score_col, use_ret_col])
    if sub.empty:
        return empty

    period_rets, exposures = [], []
    wins = trades = skipped_ara = skipped_regime = lbl_hits = lbl_total = 0

    for _, grp in sub.groupby("ts_utc", sort=True):
        if breadth_min is not None and "mkt_breadth" in grp.columns:
            br = float(grp["mkt_breadth"].iloc[0])
            if np.isfinite(br) and br < breadth_min:
                period_rets.append(0.0)
                exposures.append(0.0)
                skipped_regime += 1
                continue

        cand = grp
        if min_score is not None:
            cand = cand[cand[score_col] >= min_score]
        if filter_ara and "entry_open_1h" in cand.columns and "prev_close_1h" in cand.columns:
            prev_c = cand["prev_close_1h"].to_numpy(dtype=float)
            entry_o = cand["entry_open_1h"].to_numpy(dtype=float)
            lim = np.array([_ara_limit_pct(p) if np.isfinite(p) and p > 0 else 0.35 for p in prev_c])
            at_ara = np.isfinite(prev_c) & np.isfinite(entry_o) & (prev_c > 0) & (entry_o >= prev_c * (1.0 + lim - 0.005))
            skipped_ara += int(np.sum(at_ara))
            cand = cand.loc[~at_ara]

        if cand.empty:
            period_rets.append(0.0)
            exposures.append(0.0)
            continue

        picks = cand.nlargest(min(top_k, len(cand)), score_col)
        weights = np.minimum(
            1.0 / top_k,
            participation * picks["exec_value_idr"].fillna(0.0).to_numpy(dtype=float) / capital,
        )
        net = picks[use_ret_col].to_numpy(dtype=float) - ROUND_TRIP_COST
        period_rets.append(float(np.sum(weights * net)))
        exposures.append(float(np.sum(weights)))
        wins += int(np.sum(net > 0))
        trades += len(net)
        if label_col and label_col in picks.columns:
            lv = picks[label_col].dropna().to_numpy(dtype=float)
            lbl_hits += int(np.sum(lv == 1.0))
            lbl_total += len(lv)

    arr = np.array(period_rets, dtype=float)
    eq = np.cumprod(1.0 + np.clip(arr, -0.95, 2.0))
    peak = np.maximum.accumulate(eq)
    mdd = float(np.min((eq - peak) / peak)) if len(eq) else 0.0
    periods_per_yr = 252.0 * 7.0 / max(1, horizon)
    sd = float(np.std(arr, ddof=1)) if len(arr) > 1 else 0.0
    sharpe = float((np.mean(arr) / sd) * math.sqrt(periods_per_yr)) if sd > 1e-12 else 0.0
    return {
        "total_return": round(float(eq[-1] - 1.0), 6),
        "sharpe": round(sharpe, 4),
        "max_drawdown": round(mdd, 6),
        "win_rate": round(wins / trades, 4) if trades else 0.0,
        "trades": int(trades),
        "avg_exposure": round(float(np.mean(exposures)), 4) if exposures else 0.0,
        "skipped_ara": int(skipped_ara),
        "skipped_regime": int(skipped_regime),
        "precision_traded": round(lbl_hits / lbl_total, 4) if lbl_total else None,
    }
