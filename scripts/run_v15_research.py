"""Run the V1.5 research suite on the stored synthetic universe.

- All 9 strategies on SYNTH_NVDA (5m); 3 headline strategies on each other asset.
- Robustness (sensitivity + cost stress + walk-forward folds) for
  ma_crossover on SYNTH_NVDA (1h).
- ML comparison (persistence/ridge/logistic/MLP) on SYNTH_NVDA and SYNTH_AAPL (5m).

Everything is stored append-only/deterministically in the canonical DB.
Re-running is safe: backtests are idempotent, experiments append new runs.
All data is synthetic — results describe the synthetic universe only.
"""

from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from research_engine.service import ResearchService

ASSETS = ["SYNTH_NVDA", "SYNTH_AMD", "SYNTH_AAPL", "SYNTH_MSFT", "SYNTH_SENSEX"]
ALL_STRATEGIES = ["buy_and_hold", "cash", "ma_crossover", "momentum", "mean_reversion",
                  "breakout", "volatility_filtered_trend", "trend_following", "multi_indicator"]
HEADLINE = ["buy_and_hold", "ma_crossover", "momentum"]


def main() -> int:
    svc = ResearchService(db_path="data/store/market.db")
    started = time.time()

    print("[v15] providers:", [(p["provider_id"], p["status"]) for p in svc.list_providers()["providers"]])
    quality = svc.get_data_quality("SYNTH_NVDA", "5m")
    print(f"[v15] SYNTH_NVDA 5m quality: {quality['overall_status']} bars={quality['bar_count']} "
          f"missing={quality['missing_count']}")

    for asset in ASSETS:
        strategies = ALL_STRATEGIES if asset == "SYNTH_NVDA" else HEADLINE
        for strat in strategies:
            t0 = time.time()
            res = svc.run_backtest_experiment(asset, "5m", strat)
            if res.get("status") == "ok":
                print(f"[v15-bt] {asset} {strat}: return={res['total_return']*100:+.2f}% "
                      f"excess={res['excess_vs_buy_and_hold']*100:+.2f}pp trades={res['trade_count']} "
                      f"created={res['created']} ({time.time()-t0:.1f}s)")
            else:
                print(f"[v15-bt] {asset} {strat}: {res.get('status')} {res.get('reason', '')}")

    print("[v15] robustness on SYNTH_NVDA 1h ma_crossover ...")
    rob = svc.run_robustness("SYNTH_NVDA", "1h", "ma_crossover")
    sens = rob["parameter_sensitivity"]["summary"]
    print(f"[v15-rob] sensitivity variants={sens['n_variants']} positive_fraction={sens['positive_fraction']} "
          f"fragile={sens['fragile_by_documented_rule']}")
    cs = rob["cost_stress"]["stress"]
    print(f"[v15-rob] cost_x0={cs['cost_x0']['total_return']*100:+.2f}% "
          f"cost_x2={cs['cost_x2']['total_return']*100:+.2f}% cost_x4={cs['cost_x4']['total_return']*100:+.2f}%")
    wf = rob["walk_forward"]
    print(f"[v15-rob] walk-forward folds positive={wf.get('fold_positive_fraction')} stdev={wf.get('fold_return_stdev')}")

    for asset in ("SYNTH_NVDA", "SYNTH_AAPL"):
        print(f"[v15-ml] comparison on {asset} (5m, horizon 12) ...")
        ml = svc.run_ml_comparison(asset, "5m", horizon=12)
        if ml.get("status") == "ok":
            for name, r in ml["results"].items():
                if r.get("directional_accuracy") is not None:
                    print(f"[v15-ml] {asset} {name}: dir-acc={r['directional_accuracy']:.3f} "
                          f"mae={r.get('mae')} brier={r.get('brier')}")
                else:
                    print(f"[v15-ml] {asset} {name}: {r.get('status')} {r.get('reason', '')}")
        else:
            print(f"[v15-ml] {asset}: {ml.get('status')} {ml.get('reason', '')}")

    ans = svc.ask_analyst("Did the strategies outperform the buy-and-hold benchmark after costs?")
    print(f"[v15-analyst] {ans['status']}: {ans['answer'][:200]}")

    print(f"[v15] done in {time.time()-started:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
