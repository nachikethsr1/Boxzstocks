"""Historical backtesting engine (V1.5 §9).

Chronological simulation with explicit, configurable execution assumptions:

- Signal at bar *t* (computed from bars ≤ *t*) executes at the **open** of
  bar *t + execution_delay_bars* (default 1) — never at bar *t* itself.
- Execution price = open adjusted by slippage + spread (buys pay up, sells
  receive less), plus commission in bps with an optional per-trade minimum.
- Long-only target-weight accounting with fractional shares (documented
  research simplification), marked to close each bar.
- Benchmarks computed on the identical bars with the identical cost model:
  buy-and-hold and cash.

Simulated execution is NOT market execution. Every assumption is stored
with the result. Missing bars are simply absent rows in the input series —
the engine never trades on fabricated bars (sessions with no row are
skipped, which is announced in the result's warnings).
"""

from __future__ import annotations

from research_engine.strategies import generate_signals

DEFAULT_CONFIG = {
    "initial_balance": 10000.0,
    "commission_bps": 5.0,
    "slippage_bps": 5.0,
    "spread_bps": 0.0,
    "min_commission": 0.0,
    "execution_delay_bars": 1,
    "max_exposure": 0.95,
    "rebalance_band_fraction": 0.001,
}


def validate_config(config: dict | None) -> dict:
    cfg = dict(DEFAULT_CONFIG)
    for key, value in (config or {}).items():
        if key not in cfg:
            raise ValueError(f"unknown backtest config key {key!r}; allowed: {sorted(cfg)}")
        cfg[key] = value
    if float(cfg["initial_balance"]) <= 0:
        raise ValueError("initial_balance must be positive")
    for key in ("commission_bps", "slippage_bps", "spread_bps", "min_commission"):
        if float(cfg[key]) < 0:
            raise ValueError(f"{key} must be >= 0")
    if int(cfg["execution_delay_bars"]) < 0:
        raise ValueError("execution_delay_bars must be >= 0 (0 is allowed for diagnosis but assumes same-bar fills after the signal bar's close — see docs)")
    if not (0 < float(cfg["max_exposure"]) <= 1.0):
        raise ValueError("max_exposure must be in (0, 1]")
    if not (0 <= float(cfg["rebalance_band_fraction"]) < 0.5):
        raise ValueError("rebalance_band_fraction must be in [0, 0.5)")
    return cfg


def _run(weights: list[float], rows: list[dict], cfg: dict) -> dict:
    """Core accounting loop. weights[t] is the target at bar t (signal)."""
    n = len(rows)
    delay = int(cfg["execution_delay_bars"])
    slip = (float(cfg["slippage_bps"]) + float(cfg["spread_bps"])) / 10000.0
    comm = float(cfg["commission_bps"]) / 10000.0
    min_comm = float(cfg["min_commission"])
    max_exp = float(cfg["max_exposure"])

    # Executions are interleaved so equity at bar k reflects trades
    # executed at opens of bars ≤ k.
    cash = float(cfg["initial_balance"])
    qty = 0.0
    equity_curve = []
    trades = []
    invested_bars = 0
    turnover_notional = 0.0
    pending: dict[int, float] = {}
    for i, target in enumerate(weights):
        e = i + delay
        if e < n:
            pending[e] = min(float(target), max_exp)
    for i, row in enumerate(rows):
        if i in pending:
            target = pending.pop(i)
            open_px = float(row["open"])
            equity_pre = cash + qty * open_px  # sizing basis at execution open (no look-ahead)
            desired_value = target * equity_pre
            current_value = qty * open_px
            delta_value = desired_value - current_value
            band = float(cfg["rebalance_band_fraction"]) * equity_pre
            if abs(delta_value) > max(band, 1e-9):
                if delta_value > 0:  # buy
                    px = open_px * (1.0 + slip)
                    spend = min(delta_value, cash)
                    if spend > 0 and px > 0:
                        fee = max(spend * comm, min_comm) if spend > 0 else 0.0
                        fee = min(fee, spend * 0.5) if spend > 0 else 0.0
                        net = spend - fee
                        bought = net / px
                        qty += bought
                        cash -= spend
                        turnover_notional += spend
                        trades.append({
                            "signal_bar": i - delay, "execution_ts": int(row["ts"]),
                            "side": "buy", "price": px, "qty": bought,
                            "notional": spend, "commission": fee,
                            "slippage_cost": spend * slip,
                        })
                else:  # sell
                    px = open_px * (1.0 - slip)
                    sell_value = min(-delta_value, qty * open_px)
                    if sell_value > 0 and px > 0:
                        sold = sell_value / open_px
                        sold = min(sold, qty)
                        gross = sold * px
                        fee = max(gross * comm, min_comm)
                        fee = min(fee, gross * 0.5)
                        qty -= sold
                        cash += gross - fee
                        turnover_notional += gross
                        trades.append({
                            "signal_bar": i - delay, "execution_ts": int(row["ts"]),
                            "side": "sell", "price": px, "qty": sold,
                            "notional": gross, "commission": fee,
                            "slippage_cost": sold * open_px * slip,
                        })
        equity = cash + qty * float(row["close"])
        equity_curve.append({"ts": int(row["ts"]), "equity": round(equity, 6),
                             "cash": round(cash, 6), "qty": qty})
        if qty > 0:
            invested_bars += 1

    final = equity_curve[-1]["equity"] if equity_curve else float(cfg["initial_balance"])
    return {
        "equity_curve": equity_curve,
        "trades": trades,
        "final_equity": final,
        "total_return": (final / float(cfg["initial_balance"]) - 1.0) if cfg["initial_balance"] else None,
        "invested_bar_fraction": (invested_bars / n) if n else 0.0,
        "turnover_notional": turnover_notional,
        "trade_count": len(trades),
    }


def run_backtest(candles: list[dict], strategy_id: str, params: dict | None = None,
                 config: dict | None = None, features: dict | None = None,
                 timeframe: str = "5m") -> dict:
    """Run one strategy backtest. Returns full result with benchmarks."""
    cfg = validate_config(config)
    rows = sorted(candles, key=lambda c: int(c["ts"]))
    if len(rows) < 3:
        return {
            "status": "insufficient_data",
            "reason": f"need at least 3 bars, got {len(rows)}",
            "strategy_id": strategy_id, "config": cfg, "timeframe": timeframe,
        }
    weights = generate_signals(strategy_id, rows, features=features, params=params)
    result = _run(weights, rows, cfg)

    bench_weights = generate_signals("buy_and_hold", rows)
    bench = _run(bench_weights, rows, cfg)
    cash_run = _run([0.0] * len(rows), rows, cfg)

    warnings = []
    if int(cfg["execution_delay_bars"]) == 0:
        warnings.append("execution_delay_bars=0 assumes fills at the signal bar's own open after its close is known — "
                        "optimistic for intraday bars whose open precedes the close; treat with suspicion (diagnostic only).")
    if len(result["trades"]) == 0:
        warnings.append("strategy never traded on this data (all-flat weights): return is exactly the cash baseline.")
    gaps = sum(1 for a, b in zip(rows, rows[1:])
               if int(b["ts"]) - int(a["ts"]) > {"1m": 60, "5m": 300, "15m": 900, "30m": 1800, "1h": 3600, "1d": 86400}.get(timeframe, 300))
    if gaps:
        warnings.append(f"{gaps} inter-bar gaps wider than one {timeframe} step exist in the input; "
                        "no bars were fabricated and no trades execute at missing timestamps.")

    return {
        "status": "ok",
        "strategy_id": strategy_id,
        "params": dict(params or {}),
        "config": cfg,
        "timeframe": timeframe,
        "bar_count": len(rows),
        "first_ts": int(rows[0]["ts"]),
        "last_ts": int(rows[-1]["ts"]),
        "equity_curve": result["equity_curve"],
        "trades": result["trades"],
        "final_equity": result["final_equity"],
        "total_return": result["total_return"],
        "invested_bar_fraction": result["invested_bar_fraction"],
        "turnover_notional": result["turnover_notional"],
        "trade_count": result["trade_count"],
        "benchmarks": {
            "buy_and_hold": {
                "final_equity": bench["final_equity"], "total_return": bench["total_return"],
                "trade_count": bench["trade_count"],
                "equity_curve": bench["equity_curve"],
            },
            "cash": {"final_equity": cash_run["final_equity"], "total_return": 0.0},
        },
        "excess_vs_buy_and_hold": (
            result["total_return"] - bench["total_return"]
            if result["total_return"] is not None and bench["total_return"] is not None else None
        ),
        "warnings": warnings,
        "execution_model": "signal at bar t (close) → execute at open of bar t+delay; "
                           "price adjusted by slippage+spread; commission bps (+min) on notional; "
                           "fractional shares; long-only target weights; marked to close; "
                           "deltas smaller than rebalance_band_fraction×equity are not traded (no-trade band).",
    }
