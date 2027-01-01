"""Measured V1.5 benchmarks on the stored universe (real timings, this machine)."""

from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.store import CandleStore
from research_engine.backtest import run_backtest
from research_engine.features import compute_features
from research_engine.risk import compute_risk_metrics
from research_engine.robustness import parameter_sensitivity
from research_engine.service import ResearchService


def bench(name, fn):
    t0 = time.time()
    out = fn()
    dt = time.time() - t0
    print(f"{name}: {dt:.3f}s")
    return out, dt


def main() -> int:
    store = CandleStore("data/store/market.db")
    candles_5m = store.query_candles("SYNTH_NVDA", "5m", limit=200000)
    candles_1h = store.query_candles("SYNTH_NVDA", "1h", limit=200000)
    print(f"bars: 5m={len(candles_5m)} 1h={len(candles_1h)}")

    payload, _ = bench("compute_features (5m, 25 features)", lambda: compute_features(candles_5m, "5m"))
    feats = payload["features"]

    bench("backtest ma_crossover (1h)", lambda: run_backtest(
        candles_1h, "ma_crossover", {"fast": 10, "slow": 30}, timeframe="1h"))
    bench("backtest multi_indicator (5m, features precomputed)", lambda: run_backtest(
        candles_5m, "multi_indicator", {}, features=feats, timeframe="5m"))

    res = run_backtest(candles_1h, "ma_crossover", {"fast": 10, "slow": 30}, timeframe="1h")
    bench("risk metrics (1h curve)", lambda: compute_risk_metrics(
        res["equity_curve"], res["trades"], "1h",
        benchmark_curve=res["benchmarks"]["buy_and_hold"]["equity_curve"]))

    svc = ResearchService(db_path="data/store/market.db")
    bench("parameter_sensitivity 7 variants (1h)", lambda: parameter_sensitivity(
        candles_1h, "ma_crossover", {"fast": 10, "slow": 30},
        {"fast": [5, 20], "slow": [50, 80]}, timeframe="1h"))
    bench("analyst answer (stored evidence)", lambda: svc.ask_analyst(
        "Which strategy had the lowest historical drawdown?", persist=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
