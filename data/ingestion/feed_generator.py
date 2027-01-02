"""Python fallback fictional tick generator (mirrors the Rust feed rules).

Used when no Rust toolchain/binary is available (e.g. this sandbox). The
Rust generator in core/rust-infrastructure is the primary implementation;
both emit Tick v1 JSONL for the same fictional symbols with a seeded,
deterministic geometric-random-walk process with regime-switching
volatility. Data is fictional — never present it as real market data.
"""

from __future__ import annotations

import argparse
import json
import sys

import numpy as np

BASE_TS = 1_700_000_000
DEFAULT_SYMBOLS = ("ACME", "NOVQ", "HELX", "ORBL", "PINE", "ZETA")
_START_PRICES = [142.5, 38.2, 265.0, 83.7, 57.9, 119.3]
_SIGMAS = (0.0008, 0.0018, 0.0040)
_REGIME_TICKS = 250


def generate_ticks(n_ticks: int, seed: int = 42, symbols=DEFAULT_SYMBOLS) -> list[dict]:
    rng = np.random.default_rng(seed)
    def pick_regime():
        # Paired (sigma, drift): quiet regimes trend firmly, wild regimes drift less.
        sigma = float(rng.choice(_SIGMAS))
        scale = {0.0008: 0.0012, 0.0018: 0.0006, 0.0040: 0.0002}[sigma]
        drift = float(rng.choice([-1.0, 0.0, 1.0]) * scale * (0.5 + rng.random() * 0.5))
        return sigma, drift

    states = []
    for i, symbol in enumerate(symbols):
        sigma, drift = pick_regime()
        states.append(
            {
                "symbol": symbol,
                "price": _START_PRICES[i % len(_START_PRICES)],
                "sigma": sigma,
                "drift": drift,
                "in_regime": 0,
            }
        )
    ticks = []
    for seq in range(1, n_ticks + 1):
        st = states[(seq - 1) % len(states)]
        if st["in_regime"] >= _REGIME_TICKS:
            st["sigma"], st["drift"] = pick_regime()
            st["in_regime"] = 0
        st["in_regime"] += 1
        st["price"] = max(st["price"] * float(np.exp(st["drift"] + st["sigma"] * rng.standard_normal())), 1.0)
        spread_bps = 2.0 + float(rng.random()) * 6.0
        half = st["price"] * spread_bps * 1e-4 * 0.5
        bid = st["price"] - half
        ask = st["price"] + half
        last = bid + float(rng.random()) * (ask - bid)
        volume = 100.0 + float(rng.random()) * 5000.0 * (1.0 + st["sigma"] * 100.0)
        ticks.append(
            {
                "seq": seq,
                "symbol": st["symbol"],
                "ts": BASE_TS + seq,
                "bid": round(bid, 6),
                "ask": round(ask, 6),
                "last": round(last, 6),
                "volume": round(volume, 2),
            }
        )
    return ticks


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Generate fictional Tick v1 JSONL")
    parser.add_argument("--ticks", type=int, default=6000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--symbols", default=",".join(DEFAULT_SYMBOLS))
    parser.add_argument("--out", default="-", help="'-' = stdout")
    args = parser.parse_args(argv)
    symbols = tuple(s.strip() for s in args.symbols.split(",") if s.strip())
    if not symbols:
        parser.error("--symbols must not be empty")
    ticks = generate_ticks(args.ticks, seed=args.seed, symbols=symbols)
    out = sys.stdout if args.out == "-" else open(args.out, "w", encoding="utf-8")
    try:
        for tick in ticks:
            out.write(json.dumps(tick, separators=(",", ":")) + "\n")
    finally:
        if out is not sys.stdout:
            out.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
