"""Provider-independent historical-data adapter registry (V1.5 §5C).

Every adapter records its capabilities and licensing honestly. Only two
adapters can actually deliver candles today:

- ``synthetic_generator`` — the deterministic V1.3 generator datasets
  (``source=simulated, quality=simulated``), already in the CandleStore.
- ``user_csv`` — user-supplied educational CSV files parsed by
  ``data.ingestion.candles.parse_historical_csv``
  (``source=historical, quality=observed``; the user asserts they hold the
  rights to use the file locally — STOCKMIND cannot verify that).

``licensed_provider`` is a *capability record only*: no vendor SDK is
bundled, no credentials are read, and nothing is fetched. It exists so the
registry schema is complete and the boundary is explicit instead of implied.
Publicly viewable prices are NOT assumed redistributable or commercially
licensable. Authentication, paywalls and rate limits are never bypassed.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from data.ingestion.candles import parse_historical_csv

PROVIDERS: dict[str, dict] = {
    "synthetic_generator": {
        "provider_id": "synthetic_generator",
        "name": "STOCKMIND deterministic synthetic generator (V1.3)",
        "category": "synthetic",
        "status": "configured",
        "supported_instruments": ["SYNTH_NVDA", "SYNTH_AMD", "SYNTH_AAPL", "SYNTH_MSFT", "SYNTH_SENSEX"],
        "supported_exchanges": ["NASDAQ (fictional mapping)", "BSE (fictional mapping)"],
        "supported_intervals": ["5m", "15m", "1h"],
        "available_date_range": "252 synthetic sessions per asset (see dataset manifests)",
        "currencies": ["USD", "INR"],
        "adjustment_policy": "none (synthetic prices are generated, not adjusted)",
        "update_frequency": "regenerate deterministically (scripts/generate_v13_data.py)",
        "rate_limits": "none (local generation)",
        "licensing": "project-authored synthetic data; no third-party rights involved",
        "attribution": "labelled SYNTHETIC everywhere (source=simulated, quality=simulated)",
        "candle_source": "simulated",
        "candle_quality": "simulated",
    },
    "user_csv": {
        "provider_id": "user_csv",
        "name": "User-supplied historical CSV (local educational files)",
        "category": "user_supplied",
        "status": "configured",
        "supported_instruments": "any symbol present in the supplied file",
        "supported_exchanges": "as asserted by the user in their file/metadata",
        "supported_intervals": ["1m", "5m", "15m", "30m", "1h", "1d"],
        "available_date_range": "whatever the supplied file contains (reported per import)",
        "currencies": "as asserted by the user",
        "adjustment_policy": "as supplied; STOCKMIND does not adjust prices",
        "update_frequency": "manual file import",
        "rate_limits": "none (local files)",
        "licensing": "USER RESPONSIBILITY: the user must hold rights to use the file. "
                     "STOCKMIND cannot verify provenance beyond the file hash it records.",
        "attribution": "record the provider's required attribution in your own use",
        "candle_source": "historical",
        "candle_quality": "observed",
    },
    "fictional_feed": {
        "provider_id": "fictional_feed",
        "name": "STOCKMIND fictional demo feed (V1.0/V1.1 seeds)",
        "category": "fictional",
        "status": "configured",
        "supported_instruments": "seeded fictional symbols (see CandleStore.symbols)",
        "supported_exchanges": ["fictional"],
        "supported_intervals": ["1m", "5m", "15m", "1h"],
        "available_date_range": "seeded ranges in the canonical store",
        "currencies": ["USD (fictional units)"],
        "adjustment_policy": "none",
        "update_frequency": "reseed via scripts/seed_market_data.py",
        "rate_limits": "none (local)",
        "licensing": "project-authored fictional data",
        "attribution": "labelled fictional (source=fictional)",
        "candle_source": "fictional",
        "candle_quality": "observed",
    },
    "licensed_provider": {
        "provider_id": "licensed_provider",
        "name": "Licensed historical market-data provider (NOT CONFIGURED)",
        "category": "licensed",
        "status": "not_configured",
        "supported_instruments": [],
        "supported_exchanges": [],
        "supported_intervals": [],
        "available_date_range": "unknown — no provider agreement is configured in this build",
        "currencies": [],
        "adjustment_policy": "would follow the provider's documented policy; not implemented",
        "update_frequency": "unknown",
        "rate_limits": "provider-defined; would be honoured, never bypassed",
        "licensing": "REQUIRES a paid licence agreement, credential handling, redistribution "
                     "terms review and legal sign-off before any data could be ingested. "
                     "No code path in this build fetches from such a provider.",
        "attribution": "provider-defined; unknown until configured",
        "candle_source": None,
        "candle_quality": None,
        "honesty_note": "This record exists so licensing/coverage gaps are explicit. "
                        "STOCKMIND never fabricates real historical prices to fill them.",
    },
}


def list_providers() -> list[dict]:
    """All registered provider capability records (deep copies)."""
    import copy

    return copy.deepcopy(list(PROVIDERS.values()))


def get_provider(provider_id: str) -> dict | None:
    provider = PROVIDERS.get(provider_id)
    return copy_deep(provider) if provider else None


def copy_deep(value):
    import copy

    return copy.deepcopy(value)


def file_sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


class UserCsvAdapter:
    """User-supplied CSV adapter: parse + validate + provenance. Never imputes."""

    provider_id = "user_csv"

    def capability(self) -> dict:
        return copy_deep(PROVIDERS[self.provider_id])

    def parse_file(self, path: str, timeframe: str, default_symbol: str | None = None) -> dict:
        """Parse a CSV into validated candles. Returns candles + report +
        file hash (the raw file is the provenance record; STOCKMIND keeps
        only validated rows in the store and the import report)."""
        p = Path(path)
        if not p.is_file():
            raise ValueError(f"csv file not found: {path}")
        candles, report = parse_historical_csv(str(p), timeframe, default_symbol=default_symbol)
        return {
            "provider_id": self.provider_id,
            "path": str(p),
            "file_sha256": file_sha256(str(p)),
            "timeframe": timeframe,
            "candles": candles,
            "report": report,
            "licensing_note": PROVIDERS[self.provider_id]["licensing"],
        }
