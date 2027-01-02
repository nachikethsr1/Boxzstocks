"""Feature-engineering engine (V1.5 §7).

Every feature at bar *t* uses only candles with timestamp ≤ *t* (trailing
windows include the current bar, never future bars). Warm-up periods are
explicit ``None`` values — never back-filled. Each feature has a catalog
entry documenting formula, inputs, lookback, warm-up, units, missing-data
behaviour and limitations.

Conventions (matching ``data/indicators.py`` and the C++ engine where they
overlap): SMA = trailing mean over the full window (``None`` until warm);
EMA seeded with the first value, α=2/(span+1), masked to ``None`` until
the slow span so downstream consumers never see seed artifacts; RSI =
Wilder smoothing, masked until the first Wilder value exists; rolling
std = population std (ddof=0).
"""

from __future__ import annotations

import math
from datetime import datetime, timezone

import numpy as np

# Documented annualisation assumption: 252 trading days; intraday bars per
# 6.5h session (390 minutes). Used ONLY where a feature/metric says so.
BARS_PER_YEAR = {
    "1m": 252 * 390,
    "5m": 252 * 78,
    "15m": 252 * 26,
    "30m": 252 * 13,
    "1h": 252 * 7,   # 6.5h session → 7 one-hour bars with partial first hour
    "1d": 252,
}

FEATURE_CATALOG: dict[str, dict] = {
    "log_return": dict(category="price", formula="log(close_t / close_{t-1})", inputs="close", lookback=1, warmup=1, units="log ratio/bar", limitations="undefined across missing bars if caller passes gappy series; computed on consecutive rows as given"),
    "simple_return": dict(category="price", formula="close_t/close_{t-1} - 1", inputs="close", lookback=1, warmup=1, units="ratio/bar", limitations="same as log_return"),
    "rolling_return_12": dict(category="price", formula="sum of trailing 12 log returns", inputs="close", lookback=12, warmup=12, units="log ratio/12 bars", limitations="horizon-specific; not annualised"),
    "momentum_20": dict(category="price", formula="close_t/close_{t-20} - 1", inputs="close", lookback=20, warmup=20, units="ratio", limitations="end-point sensitive"),
    "momentum_50": dict(category="price", formula="close_t/close_{t-50} - 1", inputs="close", lookback=50, warmup=50, units="ratio", limitations="end-point sensitive"),
    "sma_distance_20": dict(category="price", formula="close_t/SMA20_t - 1", inputs="close", lookback=20, warmup=19, units="ratio", limitations="mean reversion vs trend ambiguity"),
    "sma_distance_50": dict(category="price", formula="close_t/SMA50_t - 1", inputs="close", lookback=50, warmup=49, units="ratio", limitations="slow regime adaptation"),
    "ema_distance_26": dict(category="price", formula="close_t/EMA26_t - 1", inputs="close", lookback=26, warmup=25, units="ratio", limitations="EMA seed masked until warm-up"),
    "rolling_vol_50": dict(category="price", formula="population std of trailing 50 log returns", inputs="close", lookback=50, warmup=50, units="log ratio/bar", limitations="per-bar units; use vol_annualised for cross-timeframe comparison"),
    "vol_annualised_50": dict(category="price", formula="rolling_vol_50 × sqrt(bars_per_year)", inputs="close, timeframe", lookback=50, warmup=50, units="annualised log ratio", limitations="assumes 252-day years and the documented session length"),
    "rolling_range_20": dict(category="price", formula="mean of trailing 20 (high-low)/close", inputs="OHLC", lookback=20, warmup=19, units="ratio", limitations="intraday range only; overnight gaps excluded"),
    "gap": dict(category="price", formula="open_t/close_{t-1} - 1", inputs="open, close", lookback=1, warmup=1, units="ratio", limitations="≈0 for continuous synthetic series; meaningful across sessions"),
    "volume_change": dict(category="volume", formula="volume_t/volume_{t-1} - 1", inputs="volume", lookback=1, warmup=1, units="ratio", limitations="explodes after zero-volume bars; None when prior volume is 0"),
    "relative_volume_20": dict(category="volume", formula="volume_t / mean(trailing 20 volume incl. current)", inputs="volume", lookback=20, warmup=19, units="ratio", limitations="session effects (open/close volume spikes) not removed"),
    "volume_volatility_20": dict(category="volume", formula="std(trailing 20 volume)/mean(trailing 20 volume)", inputs="volume", lookback=20, warmup=19, units="coefficient of variation", limitations="undefined when mean volume is 0"),
    "price_volume_corr_20": dict(category="volume", formula="Pearson(close, volume) over trailing 20 bars", inputs="close, volume", lookback=20, warmup=19, units="correlation [-1,1]", limitations="20 bars is a noisy window; descriptive only"),
    "rsi_14": dict(category="indicator", formula="Wilder RSI(14) on closes (matches data.indicators)", inputs="close", lookback=14, warmup=14, units="index [0,100]", limitations="bounded oscillator; thresholds are conventions, not laws"),
    "macd": dict(category="indicator", formula="EMA12 - EMA26", inputs="close", lookback=26, warmup=25, units="price units", limitations="scale depends on instrument price level"),
    "macd_signal": dict(category="indicator", formula="EMA9 of MACD", inputs="close", lookback=34, warmup=33, units="price units", limitations="lagging by construction"),
    "bollinger_pctb_20": dict(category="indicator", formula="(close - lower20)/(upper20 - lower20), ±2σ", inputs="close", lookback=20, warmup=19, units="ratio", limitations="division by zero band width → None"),
    "bollinger_bandwidth_20": dict(category="indicator", formula="(upper20-lower20)/SMA20", inputs="close", lookback=20, warmup=19, units="ratio", limitations="squeeze/regime interpretation is heuristic"),
    "atr_14": dict(category="indicator", formula="Wilder ATR(14) of true range", inputs="OHLC", lookback=14, warmup=14, units="price units", limitations="needs valid highs/lows; gaps inflate TR"),
    "adx_14": dict(category="indicator", formula="Wilder ADX(14)", inputs="OHLC", lookback=28, warmup=28, units="index [0,100]", limitations="trend-strength only; no direction"),
    "stochastic_k_14": dict(category="indicator", formula="100×(close-lowest_low14)/(highest_high14-lowest_low14)", inputs="OHLC", lookback=14, warmup=13, units="index [0,100]", limitations="flat highs/lows → None"),
    "vwap_session": dict(category="indicator", formula="cumulative Σ(typical_price×volume)/Σvolume within UTC day", inputs="OHLCV", lookback="session", warmup=0, units="price units", limitations="UTC-day sessions, not exchange sessions; None for 1d bars"),
}


def _rolling_mean(x: np.ndarray, n: int) -> np.ndarray:
    out = np.full(len(x), np.nan)
    if len(x) >= n:
        c = np.concatenate([[0.0], np.cumsum(x)])
        out[n - 1:] = (c[n:] - c[:-n]) / n
    return out


def _rolling_std(x: np.ndarray, n: int) -> np.ndarray:
    out = np.full(len(x), np.nan)
    if len(x) >= n:
        c = np.concatenate([[0.0], np.cumsum(x)])
        c2 = np.concatenate([[0.0], np.cumsum(x * x)])
        s = c[n:] - c[:-n]
        s2 = c2[n:] - c2[:-n]
        var = np.maximum(s2 / n - (s / n) ** 2, 0.0)
        out[n - 1:] = np.sqrt(var)
    return out


def _ema(x: np.ndarray, span: int) -> np.ndarray:
    out = np.empty(len(x))
    if not len(x):
        return out
    alpha = 2.0 / (span + 1.0)
    acc = x[0]
    for i, v in enumerate(x):
        acc = v if i == 0 else alpha * v + (1.0 - alpha) * acc
        out[i] = acc
    return out


def _wilder_rsi(closes: np.ndarray, period: int = 14) -> np.ndarray:
    n = len(closes)
    out = np.full(n, np.nan)
    if n < period + 1:
        return out
    delta = np.diff(closes)
    gains = np.where(delta > 0, delta, 0.0)
    losses = np.where(delta < 0, -delta, 0.0)
    avg_g = gains[:period].mean()
    avg_l = losses[:period].mean()

    def val(ag, al):
        if al == 0:
            return 100.0 if ag > 0 else 50.0
        return 100.0 - 100.0 / (1.0 + ag / al)

    out[period] = val(avg_g, avg_l)
    for i in range(period, len(delta)):
        avg_g = (avg_g * (period - 1) + gains[i]) / period
        avg_l = (avg_l * (period - 1) + losses[i]) / period
        out[i + 1] = val(avg_g, avg_l)
    return out


def _gap_records(sorted_ts: list[int], timeframe: str) -> list[dict]:
    """V1.9 D9: enumerate grid gaps in a sorted ts list. Each record marks
    the first bar AFTER a discontinuity. Default feature computation is
    row-wise (documented in the catalog), so a return spanning a gap uses
    the previous PRESENT bar — the payload now always says where that
    happens instead of leaving it silent."""
    from data.timeframes import timeframe_seconds

    step = timeframe_seconds(timeframe)
    gaps: list[dict] = []
    for i in range(1, len(sorted_ts)):
        diff = int(sorted_ts[i]) - int(sorted_ts[i - 1])
        if diff == step:
            continue
        if diff <= 0:
            kind, missing = "duplicate_or_out_of_order_ts", 0
        elif diff % step == 0:
            kind, missing = "missing_bars", diff // step - 1
        else:
            kind, missing = "misaligned_gap", 0
        gaps.append({
            "index": i,
            "from_ts": int(sorted_ts[i - 1]),
            "to_ts": int(sorted_ts[i]),
            "missing_bars": int(missing),
            "kind": kind,
        })
    return gaps


def compute_features(candles: list[dict], timeframe: str = "5m",
                     strict_gaps: bool = False) -> dict:
    """Compute the full causal feature set for ``candles`` (sorted by ts
    internally). Returns {features: {name: [float|None,...]}, catalog,
    bar_count, timeframe, sorted_ts}. Warm-up = None (never filled).

    V1.9 D9: the payload always carries ``gaps`` (grid discontinuities with
    missing-bar counts). With ``strict_gaps=True`` the series is split at
    every gap and features are computed per contiguous segment (state such
    as EMA/RSI resets at each gap — no feature ever uses bars from before an
    unobserved gap). Default ``strict_gaps=False`` preserves the V1.5
    row-wise semantics; the ``gaps`` metadata makes bridging explicit."""
    rows = sorted(candles, key=lambda c: int(c["ts"]))
    n = len(rows)
    if strict_gaps and n:
        gaps_pre = _gap_records([int(r["ts"]) for r in rows], timeframe)
        if gaps_pre:
            bounds = [0] + [g["index"] for g in gaps_pre] + [n]
            merged: dict[str, list] = {}
            catalog: dict = {}
            for s, e in zip(bounds[:-1], bounds[1:]):
                part = compute_features(rows[s:e], timeframe=timeframe, strict_gaps=False)
                catalog = part["catalog"]
                for fname, series in part["features"].items():
                    merged.setdefault(fname, []).extend(series)
            return {
                "features": merged,
                "catalog": catalog,
                "bar_count": n,
                "timeframe": timeframe,
                "ts": [int(r["ts"]) for r in rows],
                "gaps": gaps_pre,
                "gap_count": len(gaps_pre),
                "strict_gaps": True,
                "note": "strict_gaps: features computed per contiguous segment; "
                        "no feature uses bars from before a gap.",
            }
    ts = np.array([int(r["ts"]) for r in rows], dtype=np.int64)
    close = np.array([float(r["close"]) for r in rows])
    open_ = np.array([float(r["open"]) for r in rows])
    high = np.array([float(r["high"]) for r in rows])
    low = np.array([float(r["low"]) for r in rows])
    vol = np.array([float(r["volume"]) for r in rows])

    feats: dict[str, np.ndarray] = {}

    with np.errstate(divide="ignore", invalid="ignore"):
        logret = np.full(n, np.nan)
        if n > 1:
            logret[1:] = np.log(close[1:] / close[:-1])
        feats["log_return"] = logret
        sret = np.full(n, np.nan)
        if n > 1:
            sret[1:] = close[1:] / close[:-1] - 1.0
        feats["simple_return"] = sret
        # Sum of trailing 12 log returns; first valid at index 12 (12 returns).
        rr = np.full(n, np.nan)
        if n > 12:
            filled = np.where(np.isnan(logret), 0.0, logret)
            win = np.lib.stride_tricks.sliding_window_view(filled, 13)
            rr[12:] = win.sum(axis=1)
        feats["rolling_return_12"] = rr

        for lag, name in ((20, "momentum_20"), (50, "momentum_50")):
            m = np.full(n, np.nan)
            if n > lag:
                m[lag:] = close[lag:] / close[:-lag] - 1.0
            feats[name] = m

        sma20 = _rolling_mean(close, 20)
        sma50 = _rolling_mean(close, 50)
        feats["sma_distance_20"] = close / sma20 - 1.0
        feats["sma_distance_50"] = close / sma50 - 1.0
        ema26 = _ema(close, 26) if n else close.copy()
        feats["ema_distance_26"] = close / ema26 - 1.0
        if n > 25:
            feats["ema_distance_26"][:25] = np.nan

        rv50 = _rolling_std(np.where(np.isnan(logret), 0.0, logret), 50)
        if n > 50:
            rv50[:50] = np.nan  # need 50 returns → first value at index 50
        feats["rolling_vol_50"] = rv50
        feats["vol_annualised_50"] = rv50 * math.sqrt(BARS_PER_YEAR.get(timeframe, 252))

        feats["rolling_range_20"] = _rolling_mean((high - low) / close, 20)

        gap = np.full(n, np.nan)
        if n > 1:
            gap[1:] = open_[1:] / close[:-1] - 1.0
        feats["gap"] = gap

        vchg = np.full(n, np.nan)
        if n > 1:
            prev = vol[:-1]
            ok = prev > 0
            vals = np.full(n - 1, np.nan)
            vals[ok] = vol[1:][ok] / prev[ok] - 1.0
            vchg[1:] = vals
        feats["volume_change"] = vchg

        vmean20 = _rolling_mean(vol, 20)
        feats["relative_volume_20"] = np.where(vmean20 > 0, vol / vmean20, np.nan)
        vstd20 = _rolling_std(vol, 20)
        feats["volume_volatility_20"] = np.where(vmean20 > 0, vstd20 / vmean20, np.nan)

        pvc = np.full(n, np.nan)
        for i in range(19, n):
            a = close[i - 19:i + 1]
            b = vol[i - 19:i + 1]
            sa, sb = a.std(), b.std()
            if sa > 0 and sb > 0:
                with np.errstate(invalid="ignore", divide="ignore"):
                    v = float(np.corrcoef(a, b)[0, 1])
                pvc[i] = v if math.isfinite(v) else np.nan
        feats["price_volume_corr_20"] = pvc

        feats["rsi_14"] = _wilder_rsi(close, 14)

        ema12 = _ema(close, 12) if n else close.copy()
        macd = ema12 - ema26
        if n > 25:
            macd[:25] = np.nan
        feats["macd"] = macd
        sig = _ema(np.where(np.isnan(macd), 0.0, macd), 9) if n else macd.copy()
        if n > 33:
            sig[:33] = np.nan
        feats["macd_signal"] = sig

        sd20 = _rolling_std(close, 20)
        upper = sma20 + 2.0 * sd20
        lower = sma20 - 2.0 * sd20
        width = upper - lower
        feats["bollinger_pctb_20"] = np.where(width > 0, (close - lower) / width, np.nan)
        feats["bollinger_bandwidth_20"] = np.where(sma20 > 0, width / sma20, np.nan)

        # ATR / ADX (Wilder)
        atr = np.full(n, np.nan)
        adx = np.full(n, np.nan)
        if n > 15:
            tr = np.empty(n)
            tr[0] = high[0] - low[0]
            pc = close[:-1]
            tr[1:] = np.maximum(high[1:] - low[1:],
                                np.maximum(np.abs(high[1:] - pc), np.abs(low[1:] - pc)))
            p = 14
            atr_val = tr[1:p + 1].mean()
            atr[p] = atr_val
            # Wilder-compiled directional movement
            up = high[1:] - high[:-1]
            down = low[:-1] - low[1:]
            plus_dm = np.where((up > down) & (up > 0), up, 0.0)
            minus_dm = np.where((down > up) & (down > 0), down, 0.0)
            str_ = tr[1:p + 1].sum()
            sp = plus_dm[:p].sum()
            sm = minus_dm[:p].sum()
            dx_vals: list[tuple[int, float]] = []
            for i in range(p, n - 1):
                str_ = str_ - str_ / p + tr[i + 1]
                sp = sp - sp / p + plus_dm[i]
                sm = sm - sm / p + minus_dm[i]
                if str_ > 0:
                    pdm = 100.0 * sp / str_
                    mdm = 100.0 * sm / str_
                    denom = pdm + mdm
                    dx = 100.0 * abs(pdm - mdm) / denom if denom > 0 else 0.0
                else:
                    dx = 0.0
                atr[i + 1] = str_ / p
                dx_vals.append((i + 1, dx))
            if len(dx_vals) >= p:
                adx_val = float(np.mean([v for _, v in dx_vals[:p]]))
                adx[dx_vals[p - 1][0]] = adx_val
                prev_idx = dx_vals[p - 1][0]
                for idx, dx in dx_vals[p:]:
                    adx_val = (adx_val * (p - 1) + dx) / p
                    adx[idx] = adx_val
                    prev_idx = idx
        feats["atr_14"] = atr
        feats["adx_14"] = adx

        # Stochastic %K
        stoch = np.full(n, np.nan)
        for i in range(13, n):
            lo = low[i - 13:i + 1].min()
            hi = high[i - 13:i + 1].max()
            if hi > lo:
                stoch[i] = 100.0 * (close[i] - lo) / (hi - lo)
        feats["stochastic_k_14"] = stoch

        # Session VWAP (UTC day); meaningless for daily bars → None.
        vwap = np.full(n, np.nan)
        if timeframe != "1d" and n:
            typical = (high + low + close) / 3.0
            cur_day = None
            cum_pv = 0.0
            cum_v = 0.0
            for i in range(n):
                day = datetime.fromtimestamp(int(ts[i]), tz=timezone.utc).date()
                if day != cur_day:
                    cur_day = day
                    cum_pv = 0.0
                    cum_v = 0.0
                cum_pv += typical[i] * vol[i]
                cum_v += vol[i]
                if cum_v > 0:
                    vwap[i] = cum_pv / cum_v
        feats["vwap_session"] = vwap

    def clean(arr: np.ndarray) -> list:
        return [None if (v is None or (isinstance(v, float) and not math.isfinite(v))) else float(v)
                for v in arr.tolist()]

    gaps = _gap_records([int(r["ts"]) for r in rows], timeframe)
    return {
        "features": {name: clean(arr) for name, arr in feats.items()},
        "catalog": {name: FEATURE_CATALOG[name] for name in feats},
        "bar_count": n,
        "timeframe": timeframe,
        "ts": [int(t) for t in ts.tolist()],
        "gaps": gaps,
        "gap_count": len(gaps),
        "strict_gaps": False,
        "note": "All features causal (trailing windows only, current bar included). "
                "Warm-up values are None, never back-filled. "
                + ("Row-wise computation bridges the listed gaps (previous present bar "
                   "is used); pass strict_gaps=True to forbid cross-gap features."
                   if gaps else "No grid gaps in this series."),
    }
