"""Walk-forward and purged cross-validation helpers for backtesting.

Pure functions with no database access. They return index lists for train and
test folds so callers can slice their price or return series.
"""

from __future__ import annotations


def walk_forward_splits(
    n: int, *, train_size: int, test_size: int, step: int | None = None
) -> list[tuple[list[int], list[int]]]:
    """Return walk-forward folds over ``n`` observations.

    Each fold trains on ``train_size`` observations and tests on the next
    ``test_size``. Folds advance by ``step`` (defaults to ``test_size``).
    """
    if n < train_size + test_size:
        return []
    if step is None:
        step = test_size
    if step < 1:
        raise ValueError("step must be at least 1.")
    folds: list[tuple[list[int], list[int]]] = []
    start = 0
    while start + train_size + test_size <= n:
        train = list(range(start, start + train_size))
        test = list(range(start + train_size, start + train_size + test_size))
        folds.append((train, test))
        start += step
    return folds


def purged_cv_splits(
    n: int, *, n_splits: int, purge_gap: int = 0, embargo: int = 0
) -> list[tuple[list[int], list[int]]]:
    """Return purged, embargoed cross-validation folds over ``n`` observations.

    Each observation is a test point in exactly one fold. Training data excludes
    the test fold plus ``purge_gap`` observations on either side and an
    ``embargo`` tail after the test fold.
    """
    if n_splits < 2:
        raise ValueError("n_splits must be at least 2.")
    if n < n_splits:
        return []
    fold_size = n // n_splits
    folds: list[tuple[list[int], list[int]]] = []
    for split in range(n_splits):
        test_start = split * fold_size
        test_end = (split + 1) * fold_size if split < n_splits - 1 else n
        test = list(range(test_start, test_end))
        test_set = set(test)
        train: list[int] = []
        for index in range(n):
            if index in test_set:
                continue
            if test_start - purge_gap <= index < test_start:
                continue
            if test_end <= index < test_end + purge_gap:
                continue
            if test_end <= index < test_end + embargo:
                continue
            train.append(index)
        folds.append((train, test))
    return folds