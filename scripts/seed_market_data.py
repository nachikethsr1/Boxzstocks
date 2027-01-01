#!/usr/bin/env python3
"""Seed the normalized candle store from the fictional tick feed.

  generate ticks (Rust binary if STOCKMIND_RUST_BIN is set, else Python mirror)
    -> validate (shared rules)
    -> store ticks
    -> aggregate 1m candles (partial edge buckets flagged, never filled)
    -> resample ladder 5m/15m/1h/1d (complete buckets only)
    -> print per-symbol quality summary

Optionally also ingest a historical educational CSV
(--historical-csv PATH --historical-symbol SYM --historical-timeframe 1m);
historical rows are labelled source="historical" and never imputed.

Usage:
  python3 scripts/seed_market_data.py [--ticks 36000] [--seed 42]
      [--db data/store/market.db] [--clear]
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def generate_ticks(n_ticks: int, seed: int) -> list[dict]:
    rust_bin = os.environ.get("STOCKMIND_RUST_BIN")
    if rust_bin and os.path.isfile(rust_bin):
        out = subprocess.run(
            [rust_bin, "generate", "--ticks", str(n_ticks), "--seed", str(seed)],
            check=True, capture_output=True, text=True,
        ).stdout
        return [json.loads(line) for line in out.splitlines() if line.strip()]
    from data.ingestion.feed_generator import generate_ticks as py_generate

    return py_generate(n_ticks, seed=seed)


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed normalized candle store")
    parser.add_argument("--ticks", type=int, default=36000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--db", default=os.path.join(ROOT, "data/store/market.db"))
    parser.add_argument("--clear", action="store_true", help="clear existing store rows first")
    parser.add_argument("--historical-csv", default=None)
    parser.add_argument("--historical-symbol", default=None)
    parser.add_argument("--historical-timeframe", default="1m")
    args = parser.parse_args()

    from data.ingestion.candles import candles_from_ticks, parse_historical_csv
    from data.store import CandleStore
    from data.validation.validate import validate_lines

    ticks = generate_ticks(args.ticks, args.seed)
    accepted, errors = validate_lines([json.dumps(t) for t in ticks])
    if errors:
        raise SystemExit(f"generated ticks failed validation: {errors[:3]}")

    store = CandleStore(args.db)
    if args.clear:
        store.clear()

    tick_report = store.add_ticks(accepted)
    symbols = sorted({t["symbol"] for t in accepted})
    # Feed cadence: 1 tick/second globally, round-robin across symbols.
    expected_per_bar = max(1, round(60 / max(1, len(symbols))))
    candle_report = candles_from_ticks(accepted, "1m", source="fictional",
                                       expected_per_bar=expected_per_bar)
    insert_report = store.add_candles(candle_report[0])

    summary: dict = {
        "db": args.db,
        "ticks": tick_report,
        "aggregation_1m": candle_report[1],
        "insert_1m": insert_report,
        "symbols": {},
    }
    for symbol in symbols:
        ladder = store.build_timeframe_ladder(symbol)
        summary["symbols"][symbol] = {
            "1m": store.bounds(symbol, "1m")[2],
            "ladder": ladder,
            "quality_1m": store.quality_report(symbol, "1m"),
        }

    if args.historical_csv:
        candles, report = parse_historical_csv(
            args.historical_csv,
            timeframe=args.historical_timeframe,
            default_symbol=args.historical_symbol,
        )
        inserted = store.add_candles(candles)
        summary["historical_ingest"] = {"report": report, "inserted": inserted}

    print(json.dumps(summary, indent=2)[:4000])
    print("[seed] done — see quality reports above (truncated listing in console only)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
