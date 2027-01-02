"""Run V1.6 chronological decision replays on the stored synthetic universe.

- 1h replays (horizon 12) for all five synthetic assets.
- One 5m replay on SYNTH_NVDA.
- Robustness suite (thresholds ±, delayed observations, 5% missing bars)
  on SYNTH_NVDA 1h.

All decisions are persisted append-only; re-running identical inputs is
idempotent. Results describe the synthetic universe only.
"""

from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from decision_engine.service import DecisionIntelligenceService

ASSETS = ["SYNTH_NVDA", "SYNTH_AMD", "SYNTH_AAPL", "SYNTH_MSFT", "SYNTH_SENSEX"]


def _show(tag, out):
    ev = out["evaluation"]
    ac = out["accounting"]
    print(f"[{tag}] {out['symbol']} {out['timeframe']} decisions={ev['decision_counts']} "
          f"dir-acc={ev['directional_accuracy']} (n={ev['directional_n']}) "
          f"brier={ev['scenario_brier_mean']} sim-ret={ac['total_return']*100 if ac['total_return'] is not None else 0:+.2f}% "
          f"bench={ac['benchmark_buy_and_hold_return']*100 if ac['benchmark_buy_and_hold_return'] is not None else 0:+.2f}% "
          f"maxDD={ac['max_drawdown']}")


def main() -> int:
    svc = DecisionIntelligenceService(db_path="data/store/market.db")
    started = time.time()
    for asset in ASSETS:
        t0 = time.time()
        out = svc.run_replay(asset, "1h", horizon=12)
        _show(f"v16-1h {time.time()-t0:.1f}s", out)
    t0 = time.time()
    out = svc.run_replay("SYNTH_NVDA", "5m", horizon=12)
    _show(f"v16-5m {time.time()-t0:.1f}s", out)

    print("[v16] robustness on SYNTH_NVDA 1h ...")
    rob = svc.robustness("SYNTH_NVDA", "1h", horizon=12)
    for name, v in rob["variants"].items():
        acc = v["directional_accuracy"]
        print(f"[v16-rob] {name}: dir-acc={acc} (n={v['directional_n']}) "
              f"policy-ret={v['policy_return']*100 if v['policy_return'] is not None else 0:+.2f}% "
              f"counts={v['decision_counts']}")
    print(f"[v16] done in {time.time()-started:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
