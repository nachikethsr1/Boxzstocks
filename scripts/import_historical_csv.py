"""Import a user-supplied historical OHLCV CSV into the canonical store.

The CSV must contain ts|timestamp|time|datetime|date + open/high/low/close/
volume (symbol optional with --symbol). Rows failing validation are rejected
and reported — never repaired, never imputed. The import job (file SHA-256,
counts, quality status) is recorded in the research store.

Licensing is the user's responsibility: only import files you have the
rights to use locally. STOCKMIND fetches nothing from any provider.

Examples:
  python3 scripts/import_historical_csv.py --file daily.csv --timeframe 1d --symbol AAPL
  python3 scripts/import_historical_csv.py --file intraday.csv --timeframe 5m
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from research_engine.service import ResearchService


def main() -> int:
    parser = argparse.ArgumentParser(description="Import historical OHLCV CSV into STOCKMIND (canonical store)")
    parser.add_argument("--file", required=True, help="path to the CSV file")
    parser.add_argument("--timeframe", default="1d", help="1m|5m|15m|30m|1h|1d")
    parser.add_argument("--symbol", default=None, help="default symbol if the CSV has no symbol column")
    parser.add_argument("--db", default="data/store/market.db")
    args = parser.parse_args()

    svc = ResearchService(db_path=args.db)
    result = svc.import_csv(args.file, timeframe=args.timeframe, symbol=args.symbol)
    print(json.dumps({
        "job_id": result["job"]["job_id"],
        "symbol": result["job"]["symbol"],
        "timeframe": args.timeframe,
        "file_sha256": result["job"]["file_sha256"],
        "accepted": result["inserted"]["accepted"],
        "duplicates_ignored": result["inserted"]["duplicates_ignored"],
        "rejected": result["job"]["rejected_count"],
        "quality_overall": (result.get("quality") or {}).get("overall_status"),
        "licensing_note": result["licensing_note"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
