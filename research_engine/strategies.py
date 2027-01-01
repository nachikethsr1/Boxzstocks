"""Strategy research library (V1.5 §8).

Each strategy is a pure, causal function: candles (+ the causal feature
set) → target weights per bar (long-only research convention: weight in
[0, 1] = fraction of equity targeted at the next executable bar). Signals
never look ahead: the weight at bar *t* depends only on bars ≤ *t*; the
backtest engine executes at bar *t + delay*.

These are experimental research algorithms, **not** investment
recommendations. Every strategy carries metadata: id, name, description,
version, parameters (with defaults and bounds), required data, feature
dependencies, entry/exit logic, sizing/risk assumptions, supported
timeframes.
"""

from __future__ import annotations

import numpy as np


def _arr(features: dict, name: str, n: int) -> np.ndarray:
    vals = features.get(name)
    if vals is None:
        return np.full(n, np.nan)
    return np.array([np.nan if v is None else float(v) for v in vals], dtype=float)


def _ge(a, b):
    return (~np.isnan(a)) & (~np.isnan(b)) & (a >= b)


def _gt(a, b):
    return (~np.isnan(a)) & (~np.isnan(b)) & (a > b)


def _lt(a, b):
    return (~np.isnan(a)) & (~np.isnan(b)) & (a < b)


STRATEGY_LIBRARY: dict[str, dict] = {
    "buy_and_hold": dict(
        name="Buy-and-hold benchmark", version="1.0.0",
        description="Fully invested from the first executable bar; never trades again. The benchmark every active rule must beat after costs.",
        parameters={}, required_data="OHLCV", feature_dependencies=[],
        entry_logic="weight=1 from bar 0", exit_logic="never (benchmark)",
        sizing="100% target exposure (capped by max_exposure)", supported_timeframes=["1m", "5m", "15m", "30m", "1h", "1d"],
    ),
    "cash": dict(
        name="Cash / no-position baseline", version="1.0.0",
        description="Zero exposure always. The do-nothing baseline: any strategy must justify its risk and costs against staying in cash.",
        parameters={}, required_data="OHLCV", feature_dependencies=[],
        entry_logic="never enter", exit_logic="n/a",
        sizing="0% exposure", supported_timeframes=["1m", "5m", "15m", "30m", "1h", "1d"],
    ),
    "ma_crossover": dict(
        name="Moving-average crossover", version="1.0.0",
        description="Long when the fast SMA is at/above the slow SMA, flat otherwise. Classic trend baseline.",
        parameters={"fast": 10, "slow": 30}, required_data="OHLCV", feature_dependencies=["sma (computed internally)"],
        entry_logic="SMA_fast > SMA_slow", exit_logic="SMA_fast < SMA_slow",
        sizing="binary 0/1 target weight", supported_timeframes=["5m", "15m", "30m", "1h", "1d"],
    ),
    "momentum": dict(
        name="Momentum (rolling return sign)", version="1.0.0",
        description="Long when the trailing N-bar return is positive, flat otherwise.",
        parameters={"lookback": 50}, required_data="OHLCV", feature_dependencies=["momentum_N"],
        entry_logic="trailing return > 0", exit_logic="trailing return <= 0",
        sizing="binary 0/1 target weight", supported_timeframes=["5m", "15m", "30m", "1h", "1d"],
    ),
    "mean_reversion": dict(
        name="RSI mean-reversion research rule", version="1.0.0",
        description="Enter when RSI(14) falls below the oversold threshold; exit when RSI recovers above the exit threshold. A contrarian research hypothesis, expected to fail in trends — reported either way.",
        parameters={"period": 14, "entry": 30, "exit": 55}, required_data="OHLCV", feature_dependencies=["rsi_14"],
        entry_logic="RSI < entry threshold", exit_logic="RSI > exit threshold",
        sizing="binary 0/1 target weight (stateful)", supported_timeframes=["5m", "15m", "30m", "1h", "1d"],
    ),
    "breakout": dict(
        name="Donchian breakout research rule", version="1.0.0",
        description="Enter when close exceeds the prior N-bar high (excluding current bar); exit when close falls below the prior M-bar low. State machine, causal by construction.",
        parameters={"entry_n": 20, "exit_n": 10}, required_data="OHLCV", feature_dependencies=[],
        entry_logic="close > max(high[t-entry_n:t])", exit_logic="close < min(low[t-exit_n:t])",
        sizing="binary 0/1 target weight (stateful)", supported_timeframes=["5m", "15m", "30m", "1h", "1d"],
    ),
    "volatility_filtered_trend": dict(
        name="Volatility-filtered trend", version="1.0.0",
        description="MA-trend long signal, suppressed when current trailing volatility is in its own top quintile (trailing 250-bar percentile, causal).",
        parameters={"fast": 10, "slow": 30, "vol_window": 50, "pct_limit": 0.80, "pct_window": 250},
        required_data="OHLCV", feature_dependencies=["rolling_vol"],
        entry_logic="fast>slow AND vol percentile <= pct_limit", exit_logic="trend lost or vol percentile exceeded",
        sizing="binary 0/1 target weight", supported_timeframes=["5m", "15m", "30m", "1h", "1d"],
    ),
    "trend_following": dict(
        name="EMA trend-following", version="1.0.0",
        description="Long when close is above EMA(slow) and EMA(fast) is above EMA(slow).",
        parameters={"fast_span": 12, "slow_span": 26}, required_data="OHLCV", feature_dependencies=["ema (computed internally)"],
        entry_logic="close>EMA_slow and EMA_fast>=EMA_slow", exit_logic="either condition fails",
        sizing="binary 0/1 target weight", supported_timeframes=["5m", "15m", "30m", "1h", "1d"],
    ),
    "multi_indicator": dict(
        name="Multi-indicator voting rule", version="1.0.0",
        description="Four causal votes (MA trend, MACD>signal, RSI in 50–70 band, positive 50-bar momentum); long when at least `min_votes` agree. Still a heuristic — voting does not create edge.",
        parameters={"min_votes": 3}, required_data="OHLCV", feature_dependencies=["sma_distance_50", "macd", "macd_signal", "rsi_14", "momentum_50"],
        entry_logic="votes >= min_votes", exit_logic="votes < min_votes",
        sizing="binary 0/1 target weight", supported_timeframes=["5m", "15m", "30m", "1h", "1d"],
    ),
}

PARAM_BOUNDS: dict[str, dict[str, tuple]] = {
    "ma_crossover": {"fast": (2, 200), "slow": (3, 400)},
    "momentum": {"lookback": (2, 500)},
    "mean_reversion": {"period": (2, 50), "entry": (5, 50), "exit": (51, 95)},
    "breakout": {"entry_n": (2, 250), "exit_n": (2, 250)},
    "volatility_filtered_trend": {"fast": (2, 200), "slow": (3, 400), "vol_window": (5, 250), "pct_limit": (0.5, 1.0), "pct_window": (20, 1000)},
    "trend_following": {"fast_span": (2, 100), "slow_span": (3, 200)},
    "multi_indicator": {"min_votes": (1, 4)},
}


def validate_strategy_params(strategy_id: str, params: dict) -> dict:
    """Merge defaults + validate bounds; raise ValueError on bad input."""
    if strategy_id not in STRATEGY_LIBRARY:
        raise ValueError(f"unknown strategy {strategy_id!r}; known: {sorted(STRATEGY_LIBRARY)}")
    merged = dict(STRATEGY_LIBRARY[strategy_id]["parameters"])
    bounds = PARAM_BOUNDS.get(strategy_id, {})
    for key, value in (params or {}).items():
        if key not in merged:
            raise ValueError(f"strategy {strategy_id} has no parameter {key!r}")
        lo, hi = bounds.get(key, (None, None))
        if lo is not None and not (lo <= float(value) <= hi):
            raise ValueError(f"parameter {key}={value} outside allowed range [{lo}, {hi}]")
        merged[key] = value
    if strategy_id in ("ma_crossover", "volatility_filtered_trend") and int(merged["fast"]) >= int(merged["slow"]):
        raise ValueError("fast window must be < slow window")
    if strategy_id == "trend_following" and int(merged["fast_span"]) >= int(merged["slow_span"]):
        raise ValueError("fast_span must be < slow_span")
    if strategy_id == "mean_reversion" and float(merged["entry"]) >= float(merged["exit"]):
        raise ValueError("entry threshold must be < exit threshold")
    return merged


def _sma(x: np.ndarray, n: int) -> np.ndarray:
    out = np.full(len(x), np.nan)
    if len(x) >= n:
        c = np.concatenate([[0.0], np.cumsum(x)])
        out[n - 1:] = (c[n:] - c[:-n]) / n
    return out


def _ema(x: np.ndarray, span: int) -> np.ndarray:
    out = np.empty(len(x))
    if len(x) == 0:
        return out
    alpha = 2.0 / (span + 1.0)
    acc = x[0]
    for i, v in enumerate(x):
        acc = v if i == 0 else alpha * v + (1.0 - alpha) * acc
        out[i] = acc
    return out


def generate_signals(strategy_id: str, candles: list[dict], features: dict | None = None,
                     params: dict | None = None) -> list[float]:
    """Causal target weights in [0,1] per bar (bar t uses data ≤ t only)."""
    params = validate_strategy_params(strategy_id, params or {})
    rows = sorted(candles, key=lambda c: int(c["ts"]))
    n = len(rows)
    if n == 0:
        return []
    close = np.array([float(r["close"]) for r in rows])
    high = np.array([float(r["high"]) for r in rows])
    low = np.array([float(r["low"]) for r in rows])
    feats = features or {}
    w = np.zeros(n)

    if strategy_id == "buy_and_hold":
        w[:] = 1.0
    elif strategy_id == "cash":
        pass
    elif strategy_id == "ma_crossover":
        f = _sma(close, int(params["fast"]))
        s = _sma(close, int(params["slow"]))
        w = np.where(_gt(f, s), 1.0, 0.0)
    elif strategy_id == "momentum":
        lag = int(params["lookback"])
        mom = np.full(n, np.nan)
        if n > lag:
            mom[lag:] = close[lag:] / close[:-lag] - 1.0
        w = np.where(mom > 0, 1.0, 0.0)
    elif strategy_id == "mean_reversion":
        rsi = _arr(feats, "rsi_14", n)
        state = 0.0
        for i in range(n):
            v = rsi[i]
            if np.isnan(v):
                w[i] = state
                continue
            if state == 0.0 and v < float(params["entry"]):
                state = 1.0
            elif state == 1.0 and v > float(params["exit"]):
                state = 0.0
            w[i] = state
    elif strategy_id == "breakout":
        en, xn = int(params["entry_n"]), int(params["exit_n"])
        state = 0.0
        for i in range(n):
            if i >= en and state == 0.0:
                if close[i] > high[i - en:i].max():
                    state = 1.0
            elif i >= xn and state == 1.0:
                if close[i] < low[i - xn:i].min():
                    state = 0.0
            w[i] = state
    elif strategy_id == "volatility_filtered_trend":
        f = _sma(close, int(params["fast"]))
        s = _sma(close, int(params["slow"]))
        vw = int(params["vol_window"])
        logret = np.full(n, np.nan)
        if n > 1:
            logret[1:] = np.log(close[1:] / close[:-1])
        vol = np.full(n, np.nan)
        if n > vw:
            filled = np.where(np.isnan(logret), 0.0, logret)
            win = np.lib.stride_tricks.sliding_window_view(filled, vw + 1)
            vol[vw:] = win.std(axis=1)
        pw = int(params["pct_window"])
        pct = np.full(n, np.nan)
        for i in range(n):
            lo = max(0, i - pw)
            hist = vol[lo:i]
            hist = hist[~np.isnan(hist)]
            if len(hist) >= 20 and not np.isnan(vol[i]):
                pct[i] = float((hist <= vol[i]).mean())
        ok = _gt(f, s) & (pct <= float(params["pct_limit"]))
        w = np.where(ok, 1.0, 0.0)
    elif strategy_id == "trend_following":
        ef = _ema(close, int(params["fast_span"]))
        es = _ema(close, int(params["slow_span"]))
        warm = np.zeros(n, dtype=bool)
        warm[int(params["slow_span"]) - 1:] = True
        w = np.where(warm & (close > es) & (ef >= es), 1.0, 0.0)
    elif strategy_id == "multi_indicator":
        dist50 = _arr(feats, "sma_distance_50", n)
        macd = _arr(feats, "macd", n)
        msig = _arr(feats, "macd_signal", n)
        rsi = _arr(feats, "rsi_14", n)
        mom = _arr(feats, "momentum_50", n)
        votes = (
            (dist50 > 0).astype(float)
            + ((macd > msig) & ~np.isnan(macd)).astype(float)
            + ((rsi >= 50) & (rsi <= 70)).astype(float)
            + (mom > 0).astype(float)
        )
        w = np.where(votes >= int(params["min_votes"]), 1.0, 0.0)
    return [float(x) for x in w.tolist()]
