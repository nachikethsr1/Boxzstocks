"""Causal feature engineering for OHLCV bars.

Every feature at bar ``t`` uses only bars ``<= t`` (no look-ahead). The
feature count is fixed (``FEATURE_DIM``) and shared by training and
inference — the C++ engine's indicator definitions (SMA/EMA/RSI/volatility
windows) mirror these windows so Python and C++ views of the market agree.

Features (12):
  0  log-return 1 bar
  1  log-return 5 bars
  2  close vs SMA10            (close/sma10 - 1)
  3  close vs SMA30            (close/sma30 - 1)
  4  EMA12/EMA26 spread        (ema12/ema26 - 1)
  5  RSI14 normalized          ((rsi - 50) / 50)
  6  realized volatility 20    (std of log-returns)
  7  volume z-score vs SMA30   (clipped to [-5, 5], scaled /5)
  8  bar range fraction        ((high - low) / close)
  9  close position in range   ((close - low) / (high - low))
 10  drawdown from 30-bar max  (close/max30 - 1)
 11  Bollinger position 30     ((close - sma30) / (2 * std30))
"""

from __future__ import annotations

import numpy as np

FEATURE_DIM = 12

# Version of the feature definitions above. Recorded in the model registry
# and checkpoints; bump when any feature's definition changes.
FEATURE_SCHEMA_VERSION = 1

_SMA_FAST = 10
_SMA_SLOW = 30
_EMA_FAST_SPAN = 12
_EMA_SLOW_SPAN = 26
_RSI_PERIOD = 14
_VOL_WINDOW = 20
_VOLUME_WINDOW = 30
_DRAWDOWN_WINDOW = 30
_BOLLINGER_WINDOW = 30


def _rolling_mean(x: np.ndarray, window: int) -> np.ndarray:
    """Trailing mean; early values use the available prefix (causal)."""
    csum = np.concatenate([[0.0], np.cumsum(x)])
    out = np.empty_like(x, dtype=np.float64)
    for i in range(len(x)):
        start = max(0, i - window + 1)
        out[i] = (csum[i + 1] - csum[start]) / (i + 1 - start)
    return out


def _rolling_std(x: np.ndarray, window: int) -> np.ndarray:
    mean = _rolling_mean(x, window)
    sq_mean = _rolling_mean(x * x, window)
    var = np.maximum(sq_mean - mean * mean, 0.0)
    return np.sqrt(var)


def _rolling_max(x: np.ndarray, window: int) -> np.ndarray:
    out = np.empty_like(x, dtype=np.float64)
    for i in range(len(x)):
        start = max(0, i - window + 1)
        out[i] = np.max(x[start : i + 1])
    return out


def _ema(x: np.ndarray, span: int) -> np.ndarray:
    alpha = 2.0 / (span + 1.0)
    out = np.empty_like(x, dtype=np.float64)
    acc = x[0]
    for i, v in enumerate(x):
        acc = v if i == 0 else alpha * v + (1.0 - alpha) * acc
        out[i] = acc
    return out


def _rsi(close: np.ndarray, period: int = _RSI_PERIOD) -> np.ndarray:
    """Wilder-smoothed RSI in [0, 100]; 50 before seeding."""
    n = len(close)
    out = np.full(n, 50.0, dtype=np.float64)
    if n < 2:
        return out
    gains = np.zeros(n)
    losses = np.zeros(n)
    diffs = np.diff(close)
    gains[1:] = np.maximum(diffs, 0.0)
    losses[1:] = np.maximum(-diffs, 0.0)
    avg_gain = 0.0
    avg_loss = 0.0
    for i in range(1, n):
        if i <= period:
            avg_gain += gains[i] / period
            avg_loss += losses[i] / period
            if i == period:
                out[i] = _rsi_value(avg_gain, avg_loss)
        else:
            avg_gain = (avg_gain * (period - 1) + gains[i]) / period
            avg_loss = (avg_loss * (period - 1) + losses[i]) / period
            out[i] = _rsi_value(avg_gain, avg_loss)
    return out


def _rsi_value(avg_gain: float, avg_loss: float) -> float:
    if avg_loss == 0.0:
        return 100.0 if avg_gain > 0.0 else 50.0
    return 100.0 - 100.0 / (1.0 + avg_gain / avg_loss)


def build_features(bars: dict[str, np.ndarray]) -> np.ndarray:
    """Build the (n_bars, FEATURE_DIM) causal feature matrix for one symbol.

    ``bars`` must contain float arrays ``open/high/low/close/volume`` of
    equal length.
    """
    close = np.asarray(bars["close"], dtype=np.float64)
    high = np.asarray(bars["high"], dtype=np.float64)
    low = np.asarray(bars["low"], dtype=np.float64)
    volume = np.asarray(bars["volume"], dtype=np.float64)
    n = len(close)
    if n == 0:
        return np.empty((0, FEATURE_DIM), dtype=np.float32)
    eps = 1e-12

    log_ret = np.zeros(n)
    log_ret[1:] = np.log(np.maximum(close[1:], eps) / np.maximum(close[:-1], eps))
    log_ret5 = np.zeros(n)
    if n > 5:
        log_ret5[5:] = np.log(np.maximum(close[5:], eps) / np.maximum(close[:-5], eps))

    sma_fast = _rolling_mean(close, _SMA_FAST)
    sma_slow = _rolling_mean(close, _SMA_SLOW)
    ema_fast = _ema(close, _EMA_FAST_SPAN)
    ema_slow = _ema(close, _EMA_SLOW_SPAN)
    rsi = _rsi(close)
    vol = _rolling_std(log_ret, _VOL_WINDOW)

    vol_mean = _rolling_mean(volume, _VOLUME_WINDOW)
    vol_std = _rolling_std(volume, _VOLUME_WINDOW)
    volume_z = np.clip((volume - vol_mean) / (vol_std + eps), -5.0, 5.0) / 5.0

    bar_range = np.maximum(high - low, eps)
    close_pos = (close - low) / bar_range
    max30 = _rolling_max(close, _DRAWDOWN_WINDOW)
    bollinger_std = _rolling_std(close, _BOLLINGER_WINDOW)

    features = np.column_stack(
        [
            log_ret,
            log_ret5,
            close / np.maximum(sma_fast, eps) - 1.0,
            close / np.maximum(sma_slow, eps) - 1.0,
            ema_fast / np.maximum(ema_slow, eps) - 1.0,
            (rsi - 50.0) / 50.0,
            vol,
            volume_z,
            bar_range / np.maximum(close, eps),
            close_pos,
            close / np.maximum(max30, eps) - 1.0,
            (close - sma_slow) / (2.0 * bollinger_std + eps),
        ]
    )
    features = np.nan_to_num(features, nan=0.0, posinf=0.0, neginf=0.0)
    return features.astype(np.float32)
