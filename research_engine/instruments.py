"""Instrument/company registry (V1.5 §6).

Merges three sources, labelling each honestly:

1. The V1.3 catalog (``data/assets/catalog.json``) — synthetic demo assets,
   ``data_origin="synthetic"``. Company *names* there describe the fictional
   mapping, not verified real-company data feeds.
2. Symbols present in the CandleStore but not in the catalog (fictional
   seeds, user CSV imports) — metadata ``unverified`` unless recorded.
3. Registered research instruments (NVDA/AMD/AAPL/MSFT/GOOGL/AMZN/META…)
   exist in the registry as *research subjects* with ``data_origin`` taken
   from whatever is actually stored (synthetic mapping vs user-imported
   historical). If no candles exist for a ticker, availability says so —
   STOCKMIND never fabricates real historical prices.

Sector is ``None`` with ``sector_status="unverified"`` unless a verified
source is configured; none is, so no sector claims are made anywhere.
"""

from __future__ import annotations

import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CATALOG_PATH = REPO_ROOT / "data" / "assets" / "catalog.json"

# Well-known research subjects (tickers only — availability is computed from
# the store, never assumed). These are research subjects, not recommendations.
RESEARCH_TICKERS = {
    "NVDA": ("NVIDIA Corporation", "NASDAQ", "United States", "USD", "equity"),
    "AMD": ("Advanced Micro Devices", "NASDAQ", "United States", "USD", "equity"),
    "AAPL": ("Apple Inc.", "NASDAQ", "United States", "USD", "equity"),
    "MSFT": ("Microsoft Corporation", "NASDAQ", "United States", "USD", "equity"),
    "GOOGL": ("Alphabet Inc. Class A", "NASDAQ", "United States", "USD", "equity"),
    "AMZN": ("Amazon.com Inc.", "NASDAQ", "United States", "USD", "equity"),
    "META": ("Meta Platforms Inc.", "NASDAQ", "United States", "USD", "equity"),
    "SPY": ("SPDR S&P 500 ETF Trust (broad-market proxy)", "NYSE Arca", "United States", "USD", "etf"),
    "^GSPC": ("S&P 500 Index", "index", "United States", "USD", "market_index"),
}


def _load_catalog() -> list[dict]:
    try:
        data = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        return list(data.get("assets", []))
    except Exception:  # noqa: BLE001 - registry must degrade, not crash
        return []


def build_registry(store) -> list[dict]:
    """Full instrument registry with per-timeframe availability from the store."""
    instruments: dict[str, dict] = {}

    # 1) Synthetic catalog assets.
    for a in _load_catalog():
        instruments[a["asset_id"]] = {
            "internal_id": a["asset_id"],
            "ticker": a.get("symbol"),
            "display_name": a.get("display_name"),
            "name_status": "synthetic_demo_mapping",
            "exchange": a.get("exchange"),
            "country": a.get("country"),
            "currency": a.get("currency"),
            "asset_category": a.get("asset_type"),
            "sector": None,
            "sector_status": "unverified",
            "data_origin": "synthetic",
            "data_sources": ["synthetic_generator"],
            "corporate_actions": "none (synthetic series are generated unadjusted)",
        }

    # 2) Research tickers (subjects; data only if actually stored/imported).
    for ticker, (name, exch, country, ccy, cat) in RESEARCH_TICKERS.items():
        # The synthetic catalog already covers NVDA/AMD/AAPL/MSFT under
        # SYNTH_* ids; the bare ticker entry tracks any user-imported rows.
        if ticker in instruments:
            continue
        instruments[ticker] = {
            "internal_id": ticker,
            "ticker": ticker,
            "display_name": name,
            "name_status": "reference_only_not_verified_feed",
            "exchange": exch,
            "country": country,
            "currency": ccy,
            "asset_category": cat,
            "sector": None,
            "sector_status": "unverified",
            "data_origin": "none_stored_or_user_imported",
            "data_sources": ["user_csv (if imported)"],
            "corporate_actions": "unknown — depends on the user's source; STOCKMIND does not adjust",
        }

    # 3) Everything actually in the store.
    try:
        stored_symbols = store.symbols()
    except Exception:  # noqa: BLE001
        stored_symbols = []
    for sym in stored_symbols:
        if sym not in instruments:
            instruments[sym] = {
                "internal_id": sym,
                "ticker": sym,
                "display_name": None,
                "name_status": "unverified",
                "exchange": None,
                "country": None,
                "currency": None,
                "asset_category": "unknown",
                "sector": None,
                "sector_status": "unverified",
                "data_origin": "stored",
                "data_sources": ["canonical_store"],
                "corporate_actions": "unknown",
            }
        entry = instruments[sym]
        tfs: dict[str, dict] = {}
        sources: dict[str, int] = {}
        for tf in store.timeframes_for(sym):
            first, last, count = store.bounds(sym, tf)
            tfs[tf] = {"bar_count": count, "first_ts": first, "last_ts": last}
            if count:
                for c in store.query_candles(sym, tf, limit=1):
                    sources[c["source"]] = sources.get(c["source"], 0)  # presence marker
        entry["availability"] = tfs
        entry["stored_sources"] = sorted(sources.keys())
        if entry["data_origin"] == "synthetic":
            entry["data_origin"] = "synthetic"
        elif sources:
            entry["data_origin"] = "+".join(sorted(sources.keys()))

    for entry in instruments.values():
        entry.setdefault("availability", {})
        entry.setdefault("stored_sources", [])
    return sorted(instruments.values(), key=lambda e: e["internal_id"])


def find_instrument(registry: list[dict], instrument_id: str) -> dict | None:
    for entry in registry:
        if entry["internal_id"] == instrument_id or entry.get("ticker") == instrument_id:
            return entry
    return None
