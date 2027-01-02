"""Sequence dataset construction with chronological, leakage-safe splits.

Windows end at bar ``t``; inputs are features ``[t-seq_len+1 .. t]`` and
targets are derived from bars after ``t``. Splits are chronological per
symbol (70% train / 15% validation / 15% test by window-end position)
with a purge gap of ``seq_len + max(horizons) - 1`` window positions
between splits (V1.9 D7) so no training window's *label period* overlaps
any later split's *input period* — the disjointness condition for
sequence data (a purge of ``max(horizons)`` alone is insufficient when
``seq_len > 1`` because later input windows reach back ``seq_len - 1``
bars before their end).
"""

from __future__ import annotations

import numpy as np
import torch
from torch.utils.data import Dataset

from intelligence.architecture.features import build_features
from intelligence.architecture.model import REGIME_CLASSES, SIGNAL_CLASSES

DEFAULT_HORIZONS: tuple[int, ...] = (5, 20, 60)
_TREND_THRESHOLD = 0.02  # |20-bar log-return| for trending labels
_SIGNAL_THRESHOLD = 0.01  # |20-bar log-return| for BUY/SELL labels
_HIGH_VOL_THRESHOLD = 0.025  # future per-bar vol for HIGH_VOLATILITY labels
_LOW_VOL_THRESHOLD = 0.0095  # future per-bar vol at/below for LOW_VOLATILITY (quiet sideways)
_LOW_VOL_MAX_TREND = 0.01  # |20-bar log-return| ceiling for LOW_VOLATILITY


def regime_label(future_log_ret_20: float, future_vol: float) -> int:
    """Heuristic *synthetic* regime label (V1.2 rules, documented — these
    are labelling heuristics over the future window used only to create
    training targets; they do NOT represent verified real-world market
    regimes):

    - HIGH_VOLATILITY: future per-bar vol >= 0.025 (checked first)
    - TRENDING_UP / TRENDING_DOWN: |20-bar log-return| >= 0.02
    - LOW_VOLATILITY: quiet sideways — vol <= 0.0095 and |ret20| < 0.01
    - MEAN_REVERTING: remaining sideways/range-bound conditions
    """
    if future_vol >= _HIGH_VOL_THRESHOLD:
        return REGIME_CLASSES.index("HIGH_VOLATILITY")
    if future_log_ret_20 >= _TREND_THRESHOLD:
        return REGIME_CLASSES.index("TRENDING_UP")
    if future_log_ret_20 <= -_TREND_THRESHOLD:
        return REGIME_CLASSES.index("TRENDING_DOWN")
    if future_vol <= _LOW_VOL_THRESHOLD and abs(future_log_ret_20) < _LOW_VOL_MAX_TREND:
        return REGIME_CLASSES.index("LOW_VOLATILITY")
    return REGIME_CLASSES.index("MEAN_REVERTING")


def signal_label(future_log_ret_20: float) -> int:
    if future_log_ret_20 >= _SIGNAL_THRESHOLD:
        return SIGNAL_CLASSES.index("BUY")
    if future_log_ret_20 <= -_SIGNAL_THRESHOLD:
        return SIGNAL_CLASSES.index("SELL")
    return SIGNAL_CLASSES.index("HOLD")


def chronological_window_split(
    n_windows: int,
    seq_len: int,
    max_horizon: int,
    purge: int | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Split window indices [0, n_windows) chronologically with purge gaps.

    Window ``i`` ends at bar ``i + seq_len - 1``; its INPUT window spans
    ``[i, i + seq_len - 1]`` and its LABELS reach ``max_horizon`` bars past
    its end. Disjointness therefore requires the purge (in window-index
    space) to satisfy ``purge >= seq_len + max_horizon - 1``: only then does
    the last train window's label period end strictly before the first
    validation window's input period begins (and likewise val -> test).

    V1.9 D7: the previous default (``purge = max_horizon``) left a
    63-bar overlap at the defaults seq_len=64/max_horizon=60 — training
    labels were computed from bars that later appear inside validation/test
    input windows. The default now computes the disjointness bound; pass
    ``purge`` explicitly only to *increase* it.
    """
    purge = (max_horizon + seq_len - 1) if purge is None else purge
    n_train = int(0.70 * n_windows)
    n_val = int(0.15 * n_windows)
    train = np.arange(0, n_train)
    val_start = n_train + purge
    val_end = min(val_start + n_val, n_windows)
    # V1.9 D7 sizing guard: with the (correct) larger purge, the nominal
    # 70/15/15 layout may leave no test windows at all. The purge is a
    # safety invariant and is NEVER shrunk; instead validation shrinks
    # (only) so that a non-empty test segment exists when one fits.
    if val_end + purge >= n_windows and val_end - val_start > 1:
        shrunk_end = n_windows - purge - 1
        if shrunk_end > val_start:
            val_end = shrunk_end
    val = np.arange(val_start, val_end)
    test_start = val_end + purge
    test = np.arange(test_start, n_windows)
    return train, val, test


class SequenceDataset(Dataset):
    """Sliding windows over one symbol's bars with multi-task targets."""

    def __init__(
        self,
        bars: dict[str, np.ndarray],
        features: np.ndarray,
        window_ends: np.ndarray,
        seq_len: int,
        horizons: tuple[int, ...] = DEFAULT_HORIZONS,
    ) -> None:
        self.close = np.asarray(bars["close"], dtype=np.float64)
        self.features = np.asarray(features, dtype=np.float32)
        self.window_ends = np.asarray(window_ends, dtype=np.int64)
        self.seq_len = int(seq_len)
        self.horizons = tuple(horizons)

    def __len__(self) -> int:
        return len(self.window_ends)

    def __getitem__(self, index: int) -> dict[str, torch.Tensor]:
        end = int(self.window_ends[index])
        start = end - self.seq_len + 1
        x = torch.from_numpy(np.ascontiguousarray(self.features[start : end + 1]))

        close = self.close
        base = close[end]
        future_rets = np.array(
            [np.log(close[end + h] / base) if end + h < len(close) else 0.0 for h in self.horizons],
            dtype=np.float32,
        )
        h20 = min(20, len(close) - end - 1)
        if h20 >= 2:
            future_window = close[end + 1 : end + 1 + h20]
            future_vol = float(np.std(np.diff(np.log(future_window))))
            ret20 = float(np.log(future_window[-1] / base))
        else:
            future_vol = 0.0
            ret20 = 0.0
        return {
            "x": x,
            "y_returns": torch.from_numpy(future_rets),
            "y_volatility": torch.tensor(future_vol, dtype=torch.float32),
            "y_regime": torch.tensor(regime_label(ret20, future_vol), dtype=torch.long),
            "y_signal": torch.tensor(signal_label(ret20), dtype=torch.long),
        }


def build_symbol_splits(
    bars_by_symbol: dict[str, dict[str, np.ndarray]],
    seq_len: int,
    horizons: tuple[int, ...] = DEFAULT_HORIZONS,
) -> dict[str, list[SequenceDataset]]:
    """Build {'train': [...], 'val': [...], 'test': [...]} per-symbol datasets."""
    max_horizon = max(horizons)
    splits: dict[str, list[SequenceDataset]] = {"train": [], "val": [], "test": []}
    for symbol, bars in bars_by_symbol.items():
        features = build_features(bars)
        n_bars = len(bars["close"])
        # Last valid window end leaves room for the largest horizon.
        last_end = n_bars - 1 - max_horizon
        if last_end < seq_len:
            continue
        ends = np.arange(seq_len - 1, last_end + 1)
        train_idx, val_idx, test_idx = chronological_window_split(
            len(ends), seq_len, max_horizon
        )
        for name, idx in (("train", train_idx), ("val", val_idx), ("test", test_idx)):
            if len(idx):
                splits[name].append(
                    SequenceDataset(bars, features, ends[idx], seq_len, horizons)
                )
    return splits
