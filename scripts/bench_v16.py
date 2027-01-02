"""V1.6 benchmarks: stage timings on the stored synthetic universe."""

from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from decision_engine.service import DecisionIntelligenceService


def timed(label, fn):
    t0 = time.time()
    fn()
    print(f"{label}: {time.time() - t0:.3f}s")


def main() -> int:
    svc = DecisionIntelligenceService(db_path="data/store/market.db")
    timed("engine build 5m NVDA (features+prefixes)", lambda: svc._engine("SYNTH_NVDA", "5m"))
    timed("live preview 5m NVDA", lambda: svc.live_preview("SYNTH_NVDA", "5m"))
    timed("scenario analysis 5m NVDA H12", lambda: svc.scenario_analysis("SYNTH_NVDA", "5m", 12))
    timed("replay 1h NVDA (idempotent rerun)", lambda: svc.run_replay("SYNTH_NVDA", "1h", horizon=12))
    timed("analyst ask (no persist)",
          lambda: svc.ask_decision_analyst("Did the engine outperform a simple baseline?", persist=False))
    timed("overview", lambda: svc.overview())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
