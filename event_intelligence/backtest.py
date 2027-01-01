"""Sequential event backtest over one asset's candle history.

Bars are processed strictly in order: at bar t the detector sees only
bars <= t, forecasts are written immutably, and the tracker resolves
them only when their horizon elapses. The same loop drives the demo
pipeline and the leakage tests.
"""

from __future__ import annotations

import numpy as np

from event_intelligence.event_detector.detector import EventDetector
from event_intelligence.event_forecaster.forecaster import EventForecaster
from event_intelligence.event_memory.store import EventStore
from event_intelligence.event_tracker.tracker import EventTracker
from event_intelligence.observation import ListObservationProvider
from event_intelligence.probability_engine.engine import ProbabilityEngine

SKIP_TYPES = set()  # all detection types produce forecasts; insufficient handled explicitly


def run_event_backtest(
    asset_id: str,
    candles: list[dict],
    store: EventStore,
    dataset_hash: str | None = None,
    bars_per_session: int = 78,
    step: int = 6,
    warmup: int = 260,
    cooldown_bars: int = 96,
    horizons: list[str] | None = None,
    clear_existing: bool = False,
) -> dict:
    """Run detection -> forecast -> tracking over the full sequence."""
    if clear_existing:
        store.clear_asset_events(asset_id)
    closes = np.array([float(c["close"]) for c in candles])
    highs = np.array([float(c["high"]) for c in candles])
    lows = np.array([float(c["low"]) for c in candles])
    volumes = np.array([float(c["volume"]) for c in candles])
    timestamps = np.array([int(c["ts"]) for c in candles])
    n = len(candles)
    engine = ProbabilityEngine(closes, bars_per_session=bars_per_session)
    detector = EventDetector()
    forecaster = EventForecaster(store, engine, dataset_hash)
    tracker = EventTracker(store)
    tracker.load_active(asset_id)

    observations = list(ListObservationProvider(candles, asset_id))
    last_forecast_bar: dict[str, int] = {}
    created = 0
    for obs in observations:
        t = obs.bar_index
        if t >= warmup and t % step == 0:
            detections = detector.detect_at(closes, highs, lows, volumes, t)
            # Skip a lone insufficient_evidence when warmup passed and nothing fired:
            # still record it (probability engine may return insufficient per horizon),
            # but respect cooldown so the store is not flooded.
            for det in detections:
                etype = det["event_type"]
                if t - last_forecast_bar.get(etype, -10**9) < cooldown_bars:
                    continue
                det = {**det, "asset_id": asset_id}
                events = forecaster.forecast(det, t, obs.ts, obs.close, horizons=horizons)
                for ev in events:
                    tracker.register(ev)
                created += len(events)
                last_forecast_bar[etype] = t
        if t >= warmup:
            tracker.process_bar(asset_id, t, obs.ts, closes[: t + 1])
    expired = tracker.expire_remaining(asset_id)
    return {
        "asset_id": asset_id,
        "bars_processed": n,
        "events_created": created,
        "expired_at_end": len(expired),
        "dataset_hash": dataset_hash,
    }
