"""Common observation interface (V1.3 §10).

Providers deliver candles one bar at a time with full provenance:
asset_id, timestamp, timeframe, source, quality and data-availability
state. Replay/synthetic observations are NEVER labelled live. New data
sources can implement the same iterator protocol without touching the
detector/tracker.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Observation:
    asset_id: str
    ts: int
    timeframe: str
    open: float
    high: float
    low: float
    close: float
    volume: float
    source: str
    quality: str
    bar_index: int
    data_availability: str = "available"  # available | missing | delayed

    def to_dict(self) -> dict:
        return {
            "asset_id": self.asset_id,
            "ts": self.ts,
            "timeframe": self.timeframe,
            "open": self.open,
            "high": self.high,
            "low": self.low,
            "close": self.close,
            "volume": self.volume,
            "source": self.source,
            "quality": self.quality,
            "bar_index": self.bar_index,
            "data_availability": self.data_availability,
        }


class ListObservationProvider:
    """Replay provider over an in-memory candle list (synthetic or CSV)."""

    def __init__(self, candles: list[dict], asset_id: str, timeframe: str = "5m") -> None:
        self.candles = candles
        self.asset_id = asset_id
        self.timeframe = timeframe

    def __iter__(self):
        for i, c in enumerate(self.candles):
            yield Observation(
                asset_id=self.asset_id,
                ts=int(c["ts"]),
                timeframe=self.timeframe,
                open=float(c["open"]), high=float(c["high"]),
                low=float(c["low"]), close=float(c["close"]),
                volume=float(c["volume"]),
                source=c.get("source", "simulated"),
                quality=c.get("quality", "simulated"),
                bar_index=i,
            )

    def __len__(self) -> int:
        return len(self.candles)


class CandleStoreObservationProvider:
    """Provider backed by the canonical SQLite candle store (replay)."""

    def __init__(self, store, asset_id: str, timeframe: str = "5m", limit: int | None = None) -> None:
        self.store = store
        self.asset_id = asset_id
        self.timeframe = timeframe
        self.limit = limit

    def __iter__(self):
        candles = self.store.query_candles(self.asset_id, self.timeframe, limit=self.limit)
        for i, c in enumerate(candles):
            yield Observation(
                asset_id=self.asset_id,
                ts=int(c["ts"]),
                timeframe=self.timeframe,
                open=float(c["open"]), high=float(c["high"]),
                low=float(c["low"]), close=float(c["close"]),
                volume=float(c["volume"]),
                source=c.get("source", "simulated"),
                quality=c.get("quality", "simulated"),
                bar_index=i,
            )
