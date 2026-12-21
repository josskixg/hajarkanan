"""Tests for purged walk-forward time-series cross-validation."""

import numpy as np
import pandas as pd

from hajarkanan_ml.validation import purged_walk_forward_splits


def test_purged_walk_forward_enforces_gap_and_no_overlap() -> None:
    unique_dates = pd.bdate_range("2022-01-03", periods=400).strftime("%Y-%m-%d").tolist()
    date_to_pos = {d: i for i, d in enumerate(unique_dates)}

    # 3 symbols per date
    dates = pd.Series([d for d in unique_dates for _ in range(3)])
    purge = 5
    embargo = 2
    folds = purged_walk_forward_splits(
        dates,
        n_splits=4,
        purge_days=purge,
        embargo_days=embargo,
        min_train_dates=120,
    )
    assert len(folds) == 4

    seen_test_dates: set[str] = set()
    for f in folds:
        tr_dates = set(dates.iloc[f.train_idx])
        te_dates = set(dates.iloc[f.test_idx])
        assert tr_dates.isdisjoint(te_dates)
        assert te_dates.isdisjoint(seen_test_dates)
        seen_test_dates.update(te_dates)

        max_tr_pos = max(date_to_pos[d] for d in tr_dates)
        min_te_pos = min(date_to_pos[d] for d in te_dates)
        assert min_te_pos - max_tr_pos > purge + embargo
        assert len(np.intersect1d(f.train_idx, f.test_idx)) == 0
