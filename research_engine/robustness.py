"""Robustness testing (V1.5 §12).

Tools: parameter sensitivity (one-at-a-time variation), cost/slippage/
delay stress, chronological walk-forward folds, and a block-bootstrap
confidence interval for mean bar return. A documented heuristic fragility
flag is included — it is a transparent rule ("share of parameter variants
with positive total return"), NOT an arbitrary scientific score.
"""

from __future__ import annotations

import copy

import numpy as np

from research_engine.backtest import run_backtest
from research_engine.risk import compute_risk_metrics
from research_engine.strategies import validate_strategy_params


def _short(result: dict) -> dict:
    curve = result.get("equity_curve") or []
    metrics = compute_risk_metrics(curve, result.get("trades") or [],
                                   timeframe=result.get("timeframe", "5m"),
                                   benchmark_curve=(result.get("benchmarks") or {}).get("buy_and_hold", {}).get("equity_curve")) \
        if result.get("status") == "ok" else {}
    return {
        "total_return": result.get("total_return"),
        "trade_count": result.get("trade_count"),
        "max_drawdown": (metrics.get("risk") or {}).get("max_drawdown"),
        "sharpe": (metrics.get("risk") or {}).get("sharpe"),
    }


def parameter_sensitivity(candles: list[dict], strategy_id: str, base_params: dict,
                          variations: dict[str, list], config: dict | None = None,
                          timeframe: str = "5m", features: dict | None = None) -> dict:
    """Vary one parameter at a time around ``base_params``."""
    base_params = validate_strategy_params(strategy_id, base_params or {})
    rows = []
    base_result = run_backtest(candles, strategy_id, base_params, config, features, timeframe)
    rows.append({"variant": "base", "params": dict(base_params), **_short(base_result)})
    for param, values in (variations or {}).items():
        for v in values:
            if v == base_params.get(param):
                continue
            trial = dict(base_params)
            trial[param] = v
            try:
                trial = validate_strategy_params(strategy_id, trial)
            except ValueError:
                continue
            res = run_backtest(candles, strategy_id, trial, config, features, timeframe)
            rows.append({"variant": f"{param}={v}", "params": trial, **_short(res)})
    returns = [r["total_return"] for r in rows if r["total_return"] is not None]
    frac_positive = float(np.mean([r > 0 for r in returns])) if returns else None
    fragile = bool(frac_positive is not None and frac_positive < 0.5)
    return {
        "status": "ok" if rows else "insufficient_data",
        "strategy_id": strategy_id,
        "base_params": base_params,
        "variants": rows,
        "summary": {
            "n_variants": len(rows),
            "positive_fraction": frac_positive,
            "total_return_min": min(returns) if returns else None,
            "total_return_median": float(np.median(returns)) if returns else None,
            "total_return_max": max(returns) if returns else None,
            "fragile_by_documented_rule": fragile,
            "fragile_rule": "flagged when <50% of parameter variants (incl. base) finish with positive total return — "
                           "a transparent descriptive rule, not a scientific robustness score",
        },
    }


def cost_stress(candles: list[dict], strategy_id: str, params: dict | None = None,
                config: dict | None = None, timeframe: str = "5m",
                features: dict | None = None) -> dict:
    """Re-run with cost multipliers 0×/1×/2×/4× and delays 1/2/4 bars."""
    base = dict(config or {})
    out: dict[str, dict] = {}
    for mult in (0.0, 1.0, 2.0, 4.0):
        cfg = copy.deepcopy(base)
        for k in ("commission_bps", "slippage_bps", "spread_bps"):
            cfg[k] = float(base.get(k, {"commission_bps": 5.0, "slippage_bps": 5.0, "spread_bps": 0.0}[k])) * mult
        res = run_backtest(candles, strategy_id, params, cfg, features, timeframe)
        out[f"cost_x{mult:g}"] = _short(res)
    for delay in (1, 2, 4):
        cfg = copy.deepcopy(base)
        cfg["execution_delay_bars"] = delay
        res = run_backtest(candles, strategy_id, params, cfg, features, timeframe)
        out[f"delay_{delay}bar"] = _short(res)
    return {"status": "ok", "strategy_id": strategy_id, "base_config": base, "stress": out,
            "note": "Higher hypothetical costs/delays must not be assumed away; degradation is reported as measured."}


def walk_forward_folds(candles: list[dict], strategy_id: str, params: dict | None = None,
                       config: dict | None = None, n_folds: int = 4,
                       timeframe: str = "5m", features: dict | None = None) -> dict:
    """Chronological contiguous folds (expanding evaluation, no shuffling).
    Each fold is backtested on its own slice with the same fixed parameters —
    parameters are NOT re-selected per fold (that would be data snooping)."""
    rows = sorted(candles, key=lambda c: int(c["ts"]))
    if len(rows) < n_folds * 20:
        return {"status": "insufficient_data",
                "reason": f"need at least {n_folds * 20} bars for {n_folds} folds, got {len(rows)}"}
    folds = []
    bounds = np.linspace(0, len(rows), n_folds + 1).astype(int)
    # features must be sliced consistently if provided (they are per-bar lists)
    feat_by_name = features or {}
    for k in range(n_folds):
        lo, hi = int(bounds[k]), int(bounds[k + 1])
        sub_candles = rows[lo:hi]
        sub_feats = {name: vals[lo:hi] for name, vals in feat_by_name.items()} if feat_by_name else None
        res = run_backtest(sub_candles, strategy_id, params, config, sub_feats, timeframe)
        folds.append({
            "fold": k + 1,
            "first_ts": int(sub_candles[0]["ts"]), "last_ts": int(sub_candles[-1]["ts"]),
            "bars": len(sub_candles),
            **_short(res),
        })
    returns = [f["total_return"] for f in folds if f["total_return"] is not None]
    return {
        "status": "ok",
        "strategy_id": strategy_id,
        "method": "chronological contiguous folds, fixed parameters (no per-fold re-selection), no shuffling",
        "folds": folds,
        "fold_return_stdev": float(np.std(returns)) if len(returns) >= 2 else None,
        "fold_positive_fraction": float(np.mean([r > 0 for r in returns])) if returns else None,
    }


def bootstrap_mean_ci(returns: list[float], n_resamples: int = 1000, block: int = 10,
                      seed: int = 42) -> dict:
    """Block-bootstrap CI for the mean bar return. Limitations: assumes the
    observed block structure captures dependence; synthetic-data results do
    not transfer to real markets."""
    arr = np.array([r for r in returns if r is not None], dtype=float)
    if len(arr) < 30:
        return {"status": "insufficient_data", "reason": f"need ≥30 returns, got {len(arr)}"}
    rng = np.random.default_rng(seed)
    n = len(arr)
    means = []
    n_blocks = int(np.ceil(n / block))
    for _ in range(n_resamples):
        starts = rng.integers(0, n, size=n_blocks)
        sample = np.concatenate([arr[s:s + block] if s + block <= n else np.concatenate([arr[s:], arr[:s + block - n]])
                                 for s in starts])[:n]
        means.append(sample.mean())
    lo, hi = np.quantile(means, [0.025, 0.975])
    return {
        "status": "ok", "n_returns": int(n), "block": block, "n_resamples": n_resamples, "seed": seed,
        "mean_return": float(arr.mean()),
        "ci_95": [float(lo), float(hi)],
        "ci_excludes_zero": bool(lo > 0 or hi < 0),
        "note": "Block bootstrap over observed returns; dependence beyond block length is not captured.",
    }
