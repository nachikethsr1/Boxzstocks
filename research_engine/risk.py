"""Risk & performance analytics (V1.5 §11).

Every metric documents its assumptions. Metrics with insufficient samples
return ``None`` plus an explicit reason in ``insufficient`` — never a
fabricated number. Defaults: risk-free rate 0 (configurable), annualisation
via ``research_engine.features.BARS_PER_YEAR`` (252-day years, documented
session lengths). VaR/CVaR are historical (empirical quantiles of bar
returns) and require ≥100 returns.
"""

from __future__ import annotations

import math

import numpy as np

from research_engine.features import BARS_PER_YEAR


def _max_drawdown(equity: np.ndarray) -> tuple[float, int, int]:
    """Returns (max_dd_fraction, peak_idx, trough_idx) and duration measured
    below via recovery in caller."""
    peak = np.maximum.accumulate(equity)
    dd = equity / np.where(peak > 0, peak, np.nan) - 1.0
    trough = int(np.nanargmin(dd)) if len(dd) else 0
    peak_idx = int(np.argmax(equity[:trough + 1])) if trough >= 0 else 0
    return float(dd[trough]) if len(dd) else 0.0, peak_idx, trough


def _round_trips(trades: list[dict]) -> list[dict]:
    """Pair sequential buys/sells (long-only) into closed round trips."""
    trips = []
    open_lot = None
    for t in trades:
        if t["side"] == "buy":
            open_lot = t
        elif t["side"] == "sell" and open_lot is not None:
            pnl = t["qty"] * t["price"] - open_lot["qty"] * open_lot["price"] \
                - t["commission"] - open_lot["commission"]
            trips.append({
                "entry_ts": open_lot["execution_ts"], "exit_ts": t["execution_ts"],
                "pnl": pnl,
                "return_on_notional": pnl / (open_lot["qty"] * open_lot["price"])
                if open_lot["qty"] * open_lot["price"] > 0 else None,
            })
            open_lot = None
    return trips


def compute_risk_metrics(equity_curve: list[dict], trades: list[dict],
                         timeframe: str = "5m", risk_free_annual: float = 0.0,
                         benchmark_curve: list[dict] | None = None) -> dict:
    """Full metric suite for one backtest result."""
    insufficient: list[str] = []
    eq = np.array([float(p["equity"]) for p in equity_curve], dtype=float)
    n = len(eq)
    if n < 3:
        return {"status": "insufficient_data", "reason": f"need ≥3 equity points, got {n}",
                "insufficient": ["equity curve too short"]}
    bpy = BARS_PER_YEAR.get(timeframe, 252)
    rets = eq[1:] / eq[:-1] - 1.0
    rets = rets[np.isfinite(rets)]

    total_return = float(eq[-1] / eq[0] - 1.0) if eq[0] > 0 else None
    years = max(n / bpy, 1e-9)
    ann_return = float((eq[-1] / eq[0]) ** (1.0 / years) - 1.0) if eq[0] > 0 and eq[-1] > 0 else None

    vol_bar = float(rets.std()) if len(rets) >= 2 else None
    ann_vol = float(vol_bar * math.sqrt(bpy)) if vol_bar is not None else None

    rf_bar = risk_free_annual / bpy
    if vol_bar and vol_bar > 0 and len(rets) >= 2:
        sharpe = float((rets.mean() - rf_bar) / vol_bar * math.sqrt(bpy))
    else:
        sharpe = None
        insufficient.append("Sharpe undefined (zero/undefined volatility)")

    downside = rets[rets < rf_bar] - rf_bar
    if len(downside) >= 2 and downside.std() > 0:
        downside_dev = float(downside.std() * math.sqrt(bpy))
        sortino = float((rets.mean() - rf_bar) * bpy / downside_dev) if downside_dev > 0 else None
    else:
        downside_dev = None
        sortino = None
        insufficient.append("Sortino undefined (fewer than 2 downside observations)")

    max_dd, peak_i, trough_i = _max_drawdown(eq)
    # drawdown duration: bars from peak until equity recovers to that peak
    duration = None
    if peak_i < trough_i:
        peak_val = eq[peak_i]
        after = np.where(eq[trough_i:] >= peak_val)[0]
        duration = int((trough_i + int(after[0]) - peak_i)) if len(after) else int(n - 1 - peak_i)
    calmar = float(ann_return / abs(max_dd)) if (ann_return is not None and max_dd < 0) else None
    if calmar is None and max_dd == 0.0:
        insufficient.append("Calmar undefined (zero drawdown)")

    # VaR / CVaR (historical, on bar returns)
    var95 = var99 = cvar95 = None
    if len(rets) >= 100:
        var95 = float(-np.quantile(rets, 0.05))
        var99 = float(-np.quantile(rets, 0.01))
        tail = rets[rets <= np.quantile(rets, 0.05)]
        cvar95 = float(-tail.mean()) if len(tail) else None
    else:
        insufficient.append(f"VaR/CVaR require ≥100 bar returns (have {len(rets)})")

    trips = _round_trips(trades)
    wins = [t for t in trips if t["pnl"] > 0]
    losses = [t for t in trips if t["pnl"] < 0]
    win_rate = (len(wins) / len(trips)) if trips else None
    avg_gain = float(np.mean([t["pnl"] for t in wins])) if wins else None
    avg_loss = float(np.mean([t["pnl"] for t in losses])) if losses else None
    gross_profit = sum(t["pnl"] for t in wins)
    gross_loss = abs(sum(t["pnl"] for t in losses))
    profit_factor = float(gross_profit / gross_loss) if gross_loss > 0 else None
    if not trips:
        insufficient.append("trade-based metrics undefined (no closed round trips)")

    bench_total = None
    if benchmark_curve:
        b = np.array([float(p["equity"]) for p in benchmark_curve], dtype=float)
        if len(b) >= 2 and b[0] > 0:
            bench_total = float(b[-1] / b[0] - 1.0)
            # correlation of bar returns on common length
            m = min(len(rets), len(b) - 1)
            if m >= 3:
                br = b[1:m + 1] / b[:m] - 1.0
                ok = np.isfinite(br) & np.isfinite(rets[:m])
                if ok.sum() >= 3 and rets[:m][ok].std() > 0 and br[ok].std() > 0:
                    with np.errstate(invalid="ignore", divide="ignore"):
                        bench_corr = float(np.corrcoef(rets[:m][ok], br[ok])[0, 1])
                else:
                    bench_corr = None
            else:
                bench_corr = None
        else:
            bench_corr = None
    else:
        bench_corr = None

    invested = [1.0 if float(p.get("qty", 0)) > 0 else 0.0 for p in equity_curve]
    exposure = float(np.mean(invested)) if invested else 0.0

    return {
        "status": "ok",
        "assumptions": {
            "risk_free_annual": risk_free_annual,
            "bars_per_year": bpy,
            "timeframe": timeframe,
            "annualisation": "252 trading days; session lengths per features.BARS_PER_YEAR",
            "var_method": "historical empirical quantiles of bar returns (≥100 required)",
        },
        "performance": {
            "total_return": total_return,
            "annualised_return": ann_return,
            "benchmark_total_return": bench_total,
            "excess_vs_benchmark": (total_return - bench_total)
            if (total_return is not None and bench_total is not None) else None,
            "trade_count": len(trades),
            "round_trips": len(trips),
            "win_rate": win_rate,
            "average_gain": avg_gain,
            "average_loss": avg_loss,
            "profit_factor": profit_factor,
            "turnover_fraction_of_initial": None,  # filled by caller if desired
        },
        "risk": {
            "max_drawdown": float(max_dd),
            "max_drawdown_peak_index": int(peak_i),
            "max_drawdown_trough_index": int(trough_i),
            "max_drawdown_duration_bars": duration,
            "volatility_bar": vol_bar,
            "volatility_annualised": ann_vol,
            "downside_deviation_annualised": downside_dev,
            "sharpe": sharpe,
            "sortino": sortino,
            "calmar": calmar,
            "var_95_bar": var95,
            "var_99_bar": var99,
            "cvar_95_bar": cvar95,
            "exposure_bar_fraction": exposure,
            "benchmark_return_correlation": bench_corr,
        },
        "insufficient": insufficient,
        "round_trip_sample": trips[:20],
    }
