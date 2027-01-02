"""V1.3 bootstrap pipeline: synthetic datasets -> canonical store -> profiles -> events.

  python3 scripts/generate_v13_data.py                # full demo (252 sessions × 78 bars × 5 assets)
  python3 scripts/generate_v13_data.py --quick        # small smoke scale (20 sessions)
  python3 scripts/generate_v13_data.py --assets SYNTH_NVDA --skip-events

All data produced is synthetic (source=simulated, quality=simulated) and
stored in the canonical SQLite database (data/store/market.db) alongside
the generated CSV/manifest files under data/synthetic/.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate V1.3 synthetic datasets + profiles + events")
    parser.add_argument("--sessions", type=int, default=252)
    parser.add_argument("--bars-per-session", type=int, default=78)
    parser.add_argument("--assets", nargs="*", default=None, help="subset of asset ids (default: all catalog assets)")
    parser.add_argument("--db", default="data/store/market.db")
    parser.add_argument("--quick", action="store_true", help="20 sessions (tests/smoke)")
    parser.add_argument("--skip-generate", action="store_true", help="reuse existing CSVs/manifests")
    parser.add_argument("--skip-load", action="store_true")
    parser.add_argument("--skip-profiles", action="store_true")
    parser.add_argument("--skip-events", action="store_true")
    parser.add_argument("--force-profiles", action="store_true")
    args = parser.parse_args()

    sessions = 20 if args.quick else args.sessions

    from asset_intelligence.profile_manager.manager import ProfileManager
    from asset_intelligence.profile_manager.store import AssetIntelligenceStore
    from data.store import CandleStore
    from data_generation.assets import load_catalog
    from data_generation.generator import generate_asset_dataset, read_dataset_csv, read_manifest
    from event_intelligence.backtest import run_event_backtest
    from event_intelligence.evaluation.evaluate import evaluate_and_store
    from event_intelligence.event_memory.store import EventStore

    catalog = load_catalog()
    asset_ids = args.assets or [a["asset_id"] for a in catalog["assets"]]
    summary: dict = {"assets": {}, "notice": "SYNTHETIC EDUCATIONAL DATA — NOT REAL MARKET PRICES"}

    store = CandleStore(args.db) if not args.skip_load else None
    index = AssetIntelligenceStore(args.db)
    index.upsert_catalog(catalog["assets"])
    event_store = EventStore(args.db) if not args.skip_events else None
    profiles = ProfileManager(db_path=args.db)

    for asset_id in asset_ids:
        started = time.perf_counter()
        info: dict = {}
        if args.skip_generate:
            manifest = read_manifest(asset_id)
            if manifest is None:
                raise SystemExit(f"--skip-generate but no dataset for {asset_id}; run generation first")
            candles = read_dataset_csv(asset_id)
        else:
            result = generate_asset_dataset(
                asset_id, n_sessions=sessions, bars_per_session=args.bars_per_session)
            manifest = result["manifest"]
            candles = result["candles"]
            info["validation_valid"] = result["validation"]["valid"]
        info.update({
            "dataset_hash": manifest["dataset_hash"],
            "candle_count": manifest["candle_count"],
            "seed": manifest["seed"],
        })
        index.upsert_manifest(asset_id, manifest)

        if store is not None:
            # Remove any previous rows for this symbol/tf so regeneration is clean + idempotent.
            existing = store.query_candles(asset_id, "5m", limit=1000000)
            if existing:
                with store._connect() as conn:
                    conn.execute("DELETE FROM candles WHERE symbol = ? OR symbol = ?", (asset_id, asset_id))
                    conn.commit()
            inserted = store.add_candles(candles)
            ladder = {}
            for coarser in ("15m", "1h"):
                ladder[coarser] = store.resample_to(asset_id, coarser)
            info["store_inserted"] = inserted["accepted"]
            info["store_rejected"] = len(inserted.get("rejected", []))
            info["ladder"] = {k: {"accepted": v.get("accepted"), "dropped_incomplete": v.get("dropped_incomplete_buckets")} for k, v in ladder.items()}

        if not args.skip_profiles:
            res = profiles.ensure_profile(asset_id, force=args.force_profiles)
            info["profile_cached"] = res["cached"]
            info["profile_version"] = res["status"].get("profile_version")

        if event_store is not None:
            bt = run_event_backtest(
                asset_id, candles, event_store,
                dataset_hash=manifest["dataset_hash"],
                bars_per_session=args.bars_per_session,
                clear_existing=True,
            )
            info["events_created"] = bt["events_created"]
            info["events_expired_at_end"] = bt["expired_at_end"]
            evaluation = evaluate_and_store(event_store, asset_id)
            ov = evaluation["overall"]
            info["event_evaluation"] = {
                "scored_events": ov["scored_events"],
                "accuracy": ov["accuracy"],
                "brier_score": ov["brier_score"],
                "climatology_brier_score": ov["climatology_brier_score"],
                "calibration_error": ov["calibration_error"],
            }
        info["duration_s"] = round(time.perf_counter() - started, 2)
        summary["assets"][asset_id] = info
        print(f"[v13] {asset_id}: {info['candle_count']} candles hash={info['dataset_hash'][:12]}… "
              f"profile_v{info.get('profile_version')} events={info.get('events_created')} ({info['duration_s']}s)", flush=True)

    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
