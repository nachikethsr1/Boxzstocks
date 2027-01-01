"""Run the V1.4 cross-asset experiment registry + event detection into SQLite.

  python3 scripts/run_cross_asset_experiments.py [--db data/store/market.db] [--skip-events]
  python3 scripts/bench_cross_asset.py

Experiments are append-only; event detection is idempotent per dataset hash.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main() -> int:
    parser = argparse.ArgumentParser(description="Run V1.4 cross-asset experiments + events")
    parser.add_argument("--db", default="data/store/market.db")
    parser.add_argument("--timeframe", default="5m")
    parser.add_argument("--skip-events", action="store_true")
    parser.add_argument("--skip-experiments", action="store_true")
    args = parser.parse_args()

    from cross_asset_intelligence.service import CrossAssetService

    service = CrossAssetService(db_path=args.db)
    summary: dict = {"db": args.db, "timeframe": args.timeframe, "data_origin": "synthetic"}

    if not args.skip_events:
        result = service.detect_and_store_events(timeframe=args.timeframe)
        summary["events"] = result
        print(f"[v14-events] detected={result['detected']} created={result['created']}", flush=True)

    if not args.skip_experiments:
        result = service.run_and_store_experiments(timeframe=args.timeframe)
        summary["experiments"] = result
        stored = service.get_cross_asset_experiment_results(limit=20)
        for exp in stored["experiments"]:
            metrics = exp.get("metrics", {})
            headline = {k: metrics.get(k) for k in
                        ("mean_max_abs_change", "mean_overlap", "co_membership_agreement",
                         "ew_cumulative_final_percent", "macro_f1", "divergence_events") if k in metrics}
            print(f"[v14-exp] {exp['experiment_id']} {exp['kind']} {headline}", flush=True)
            if exp["kind"] == "cross_feature_predictive_check":
                print(json.dumps(metrics.get("results", {}), indent=2), flush=True)

    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
