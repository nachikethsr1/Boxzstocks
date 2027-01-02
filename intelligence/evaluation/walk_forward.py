"""Chronological walk-forward evaluation splits (leakage-safe by construction).

Protocol (expanding window): the final ``n_folds * test_frac`` of windows
are carved into consecutive test folds. For each fold, training uses all
windows before the fold's validation segment, validation is the segment
immediately before the test fold, and a **purge gap** separates train→val
and val→test.

V1.9 D7 — correct disjointness bound: window ``i``'s INPUT spans bars
``[i, i + seq_len - 1]`` (window-index space = bar space for consecutive
windows) and its LABELS reach ``max_horizons`` bars past its end. The
previous claim that a purge of ``max(horizons)`` "guarantees no target
overlaps a later split's inputs" is FALSE: with seq_len=64 and horizon=60
the last train window's label period extends 63 bars into the first
validation window's input period. Disjointness requires
``purge >= seq_len + max_horizons - 1`` window positions, which is now the
computed default (``purge=None``). Passing an explicit smaller purge is
possible for experimentation but voids the disjointness guarantee.

All indices are positions in a symbol's window-end array (see
``datasets.sequence_dataset``), so the invariants are directly testable:

- train indices < val indices < test indices (strict chronology)
- gap(val_start - train_end) >= purge and gap(test_start - val_end) >= purge
- folds' test segments are disjoint, ordered, and cover the tail
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class FoldSpec:
    fold: int
    train_range: tuple[int, int]  # [start, end) in window-index space
    val_range: tuple[int, int]
    test_range: tuple[int, int]
    purge: int

    def to_dict(self) -> dict:
        return {
            "fold": self.fold,
            "train": list(self.train_range),
            "validation": list(self.val_range),
            "test": list(self.test_range),
            "purge_windows": self.purge,
        }

    def indices(self, window_ends: np.ndarray) -> dict[str, np.ndarray]:
        return {
            "train": window_ends[self.train_range[0] : self.train_range[1]],
            "val": window_ends[self.val_range[0] : self.val_range[1]],
            "test": window_ends[self.test_range[0] : self.test_range[1]],
        }


def make_walk_forward_folds(
    n_windows: int,
    n_folds: int = 3,
    val_frac: float = 0.12,
    test_frac: float = 0.15,
    purge: int | None = None,
    min_train_windows: int = 100,
    seq_len: int = 64,
    max_horizon: int = 60,
) -> list[FoldSpec]:
    """Build expanding-window fold specs over ``n_windows`` window positions.

    ``purge=None`` (default) computes the V1.9 D7 disjointness bound
    ``seq_len + max_horizon - 1``. Defaults match ``ModelConfig``
    (seq_len=64, horizons up to 60); pass the experiment's actual values.
    """
    if purge is None:
        purge = seq_len + max_horizon - 1
    if n_folds < 1:
        raise ValueError("n_folds must be >= 1")
    if purge < 0:
        raise ValueError("purge must be >= 0")
    test_len = int(test_frac * n_windows)
    val_len = int(val_frac * n_windows)
    if test_len < 1 or val_len < 1:
        raise ValueError("window count too small for the requested fractions")

    folds: list[FoldSpec] = []
    for fold in range(n_folds):
        test_end = n_windows - (n_folds - 1 - fold) * test_len
        test_start = test_end - test_len
        val_end = test_start - purge
        val_start = val_end - val_len
        train_end = val_start - purge
        train_start = 0
        if train_end - train_start < min_train_windows:
            raise ValueError(
                f"fold {fold}: only {train_end - train_start} training windows "
                f"(< min_train_windows={min_train_windows}); reduce n_folds or "
                "increase the dataset size"
            )
        if val_start < train_end or test_start < val_end:
            raise ValueError(f"fold {fold}: purge overlaps next split (invariant violated)")
        folds.append(
            FoldSpec(
                fold=fold,
                train_range=(train_start, train_end),
                val_range=(val_start, val_end),
                test_range=(test_start, test_end),
                purge=purge,
            )
        )
    return folds


def assert_fold_integrity(spec: FoldSpec) -> None:
    """Raise AssertionError if a fold spec violates chronology/purge rules."""
    (tr_s, tr_e), (va_s, va_e), (te_s, te_e) = spec.train_range, spec.val_range, spec.test_range
    assert tr_s == 0, "expanding-window training must start at 0"
    assert tr_e <= va_s, "train must end before validation starts"
    assert va_e <= te_s, "validation must end before test starts"
    assert va_s - tr_e >= spec.purge, "train->val purge gap too small (leakage risk)"
    assert te_s - va_e >= spec.purge, "val->test purge gap too small (leakage risk)"
    assert tr_e > tr_s and va_e > va_s and te_e > te_s, "empty split segment"
