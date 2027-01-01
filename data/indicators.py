"""Indicator computations over candle closes (mirror of C++ definitions).

These definitions intentionally match the C++ engine
(``core/cpp-engine/src/indicators.cpp``) and the Python feature windows so
the dashboard, MCP tools and simulation engine agree:

- SMA(n): trailing mean of the last n closes (prefix mean while warming up)
- EMA(span): alpha = 2/(span+1), seeded with the first close
- RSI(14): Wilder smoothing; 50 while unseeded / flat

Everything here is pure and deterministic: same closes in -> same values.
"""

from __future__ import annotations

SMA_FAST = 10
SMA_SLOW = 30
EMA_FAST_SPAN = 12
EMA_SLOW_SPAN = 26
RSI_PERIOD = 14

SUPPORTED_INDICATORS = ("SMA10", "SMA30", "EMA12", "EMA26", "RSI14")


def sma(values: list[float], window: int) -> list[float]:
    out: list[float] = []
    total = 0.0
    for i, v in enumerate(values):
        total += v
        if i >= window:
            total -= values[i - window]
        out.append(total / min(i + 1, window))
    return out


def ema(values: list[float], span: int) -> list[float]:
    if not values:
        return []
    alpha = 2.0 / (span + 1.0)
    out: list[float] = []
    acc = values[0]
    for i, v in enumerate(values):
        acc = v if i == 0 else alpha * v + (1.0 - alpha) * acc
        out.append(acc)
    return out


def rsi(values: list[float], period: int = RSI_PERIOD) -> list[float]:
    n = len(values)
    out = [50.0] * n
    if n < 2:
        return out
    avg_gain = 0.0
    avg_loss = 0.0
    for i in range(1, n):
        change = values[i] - values[i - 1]
        gain = change if change > 0 else 0.0
        loss = -change if change < 0 else 0.0
        if i <= period:
            avg_gain += gain / period
            avg_loss += loss / period
            if i == period:
                out[i] = _rsi_value(avg_gain, avg_loss)
        else:
            avg_gain = (avg_gain * (period - 1) + gain) / period
            avg_loss = (avg_loss * (period - 1) + loss) / period
            out[i] = _rsi_value(avg_gain, avg_loss)
    return out


def _rsi_value(avg_gain: float, avg_loss: float) -> float:
    if avg_loss == 0.0:
        return 100.0 if avg_gain > 0.0 else 50.0
    return 100.0 - 100.0 / (1.0 + avg_gain / avg_loss)


def compute_indicators(closes: list[float]) -> dict[str, list[float]]:
    """All supported indicator series aligned with ``closes``."""
    return {
        "SMA10": sma(closes, SMA_FAST),
        "SMA30": sma(closes, SMA_SLOW),
        "EMA12": ema(closes, EMA_FAST_SPAN),
        "EMA26": ema(closes, EMA_SLOW_SPAN),
        "RSI14": rsi(closes, RSI_PERIOD),
    }
