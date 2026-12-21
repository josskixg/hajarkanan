"""Purged walk-forward time-series cross-validation with embargo gap.

Prevents forward-label leakage across train/test boundaries by enforcing that
every training date `d_train` satisfies:
    index(d_train) <= test_start_idx - 1 - purge_days - embargo_days
(equivalently, strictly `purge_days + embargo_days` trading days separated from
the first test observation).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class WalkForwardFold:
    fold: int
    train_idx: np.ndarray
    test_idx: np.ndarray
    train_start: str
    train_end: str
    test_start: str
    test_end: str


def purged_walk_forward_splits(
    dates: pd.Series,
    *,
    n_splits: int = 4,
    purge_days: int = 5,
    embargo_days: int = 2,
    min_train_dates: int = 252,
    expanding: bool = True,
) -> list[WalkForwardFold]:
    """Generate non-overlapping expanding (or rolling) walk-forward date folds.

    Args:
        dates: Series of ISO date strings (YYYY-MM-DD) aligned with dataset rows.
        n_splits: Desired number of sequential test folds.
        purge_days: Gap matching the forward label horizon (e.g. 5 for 5d labels).
        embargo_days: Extra safety buffer days after the purge window.
        min_train_dates: Minimum unique trading days required before the first test fold.
        expanding: True for expanding training window, False for fixed-size rolling window.
    """
    if n_splits < 1:
        raise ValueError(f"n_splits must be >= 1, got {n_splits}")
    if purge_days < 0 or embargo_days < 0:
        raise ValueError("purge_days and embargo_days must be >= 0")

    date_arr = dates.astype(str).to_numpy()
    unique_dates = np.array(sorted(set(date_arr)))
    total_dates = len(unique_dates)
    gap = purge_days + embargo_days

    available_for_test = total_dates - min_train_dates - gap
    if available_for_test < n_splits:
        # Gracefully shrink min_train_dates for smaller smoke datasets while preserving purge+embargo.
        min_train_dates = max(30, total_dates - gap - max(20, n_splits * 10))
        available_for_test = total_dates - min_train_dates - gap
        if available_for_test < 2:
            raise ValueError(
                f"Insufficient unique dates ({total_dates}) for purged walk-forward CV "
                f"with purge={purge_days}, embargo={embargo_days}."
            )

    actual_splits = min(n_splits, available_for_test)
    test_size = available_for_test // actual_splits
    if test_size < 1:
        raise ValueError("Computed test fold size < 1.")

    folds: list[WalkForwardFold] = []
    first_test_start = min_train_dates + gap

    for k in range(actual_splits):
        t_start = first_test_start + k * test_size
        t_end = t_start + test_size if k < actual_splits - 1 else total_dates
        if t_start >= total_dates or t_end <= t_start:
            break

        tr_end = t_start - gap  # exclusive upper bound on date index
        if tr_end <= 0:
            continue
        tr_start = 0 if expanding else max(0, tr_end - min_train_dates)

        train_dates = set(unique_dates[tr_start:tr_end])
        test_dates = set(unique_dates[t_start:t_end])

        train_mask = np.isin(date_arr, list(train_dates))
        test_mask = np.isin(date_arr, list(test_dates))
        train_idx = np.flatnonzero(train_mask)
        test_idx = np.flatnonzero(test_mask)
        if len(train_idx) == 0 or len(test_idx) == 0:
            continue

        folds.append(
            WalkForwardFold(
                fold=len(folds) + 1,
                train_idx=train_idx,
                test_idx=test_idx,
                train_start=str(unique_dates[tr_start]),
                train_end=str(unique_dates[tr_end - 1]),
                test_start=str(unique_dates[t_start]),
                test_end=str(unique_dates[t_end - 1]),
            )
        )

    return folds
