"""Python mirror of the Rust Tick v1 validator.

Same rules as core/rust-infrastructure/src/validate.rs: finite positive
prices, bid <= ask, last within spread (tiny tolerance), non-negative
volume, symbol charset/length, globally increasing seq, non-decreasing
per-symbol timestamps. Used when the Rust binary is unavailable; the Rust
validator remains the primary implementation.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys

_SYMBOL_RE = re.compile(r"^[A-Z][A-Z0-9.\-]{0,11}$")


class TickValidator:
    def __init__(self) -> None:
        self.last_seq: int | None = None
        self.last_ts: dict[str, int] = {}
        self.accepted = 0
        self.rejected = 0

    def _check(self, tick: dict) -> str | None:
        symbol = tick.get("symbol")
        if not isinstance(symbol, str) or not _SYMBOL_RE.match(symbol):
            return f"invalid symbol {symbol!r}"
        for field in ("bid", "ask", "last", "volume"):
            value = tick.get(field)
            if not isinstance(value, (int, float)) or not math.isfinite(float(value)):
                return f"field '{field}' missing or non-finite"
        if tick["bid"] <= 0 or tick["ask"] <= 0 or tick["last"] <= 0:
            return "prices must be > 0"
        if tick["volume"] < 0:
            return "volume must be >= 0"
        if tick["bid"] > tick["ask"]:
            return "crossed market: bid > ask"
        tol = tick["ask"] * 1e-9 + 1e-12
        if tick["last"] < tick["bid"] - tol or tick["last"] > tick["ask"] + tol:
            return "last outside [bid, ask]"
        seq = tick.get("seq")
        ts = tick.get("ts")
        if not isinstance(seq, int) or not isinstance(ts, int):
            return "seq/ts must be integers"
        if self.last_seq is not None and seq <= self.last_seq:
            return f"seq not increasing: prev {self.last_seq}, got {seq}"
        prev_ts = self.last_ts.get(symbol)
        if prev_ts is not None and ts < prev_ts:
            return f"timestamp decreased for {symbol}: prev {prev_ts}, got {ts}"
        return None

    def validate_line(self, line: str) -> tuple[dict | None, str | None]:
        """Return (tick, None) on accept, (None, error) on reject, (None, None) on blank."""
        if not line.strip():
            return None, None
        try:
            tick = json.loads(line)
        except json.JSONDecodeError as exc:
            self.rejected += 1
            return None, f"parse error: {exc}"
        error = self._check(tick)
        if error is not None:
            self.rejected += 1
            return None, error
        self.last_seq = tick["seq"]
        self.last_ts[tick["symbol"]] = tick["ts"]
        self.accepted += 1
        return tick, None


def validate_lines(lines) -> tuple[list[dict], list[dict]]:
    validator = TickValidator()
    accepted: list[dict] = []
    errors: list[dict] = []
    for i, line in enumerate(lines, start=1):
        tick, error = validator.validate_line(line)
        if tick is not None:
            accepted.append(tick)
        elif error is not None:
            errors.append({"line": i, "error": error})
    return accepted, errors


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Validate/check Tick v1 JSONL")
    parser.add_argument("path", nargs="?", default="-", help="file path or '-' for stdin")
    parser.add_argument("--check-only", action="store_true", help="print stats JSON instead of ticks")
    args = parser.parse_args(argv)

    text = sys.stdin.read() if args.path == "-" else open(args.path, encoding="utf-8").read()
    lines = text.splitlines()
    if args.check_only:
        accepted, errors = validate_lines(lines)
        symbols: dict[str, int] = {}
        for tick in accepted:
            symbols[tick["symbol"]] = symbols.get(tick["symbol"], 0) + 1
        print(
            json.dumps(
                {
                    "accepted": len(accepted),
                    "rejected": len(errors),
                    "symbols": symbols,
                    "errors": errors[:20],
                }
            )
        )
        return 2 if errors else 0

    validator = TickValidator()
    for i, line in enumerate(lines, start=1):
        tick, error = validator.validate_line(line)
        if tick is not None:
            print(json.dumps(tick, separators=(",", ":")))
        elif error is not None:
            print(json.dumps({"line": i, "error": error}), file=sys.stderr)
    print(
        json.dumps({"accepted": validator.accepted, "rejected": validator.rejected}),
        file=sys.stderr,
    )
    return 2 if validator.rejected else 0


if __name__ == "__main__":
    raise SystemExit(main())
