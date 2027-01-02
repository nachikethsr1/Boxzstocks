"""Multi-horizon event forecaster.

For each detector finding, one immutable forecast record is written per
horizon (1h / 4h / 24h / 1w in trading bars). Probabilities come from the
empirical probability engine or are null with
``uncertainty="insufficient_evidence"`` — never invented. Invalidation
conditions are machine-checkable where possible.
"""

from __future__ import annotations

import numpy as np

from event_intelligence.event_memory.store import EventStore
from event_intelligence.probability_engine.engine import ProbabilityEngine

MODEL_VERSION = "event-engine-1.0"

_DIRECTION_BY_TYPE = {
    "possible_upward_movement": "upward",
    "possible_recovery": "upward",
    "possible_downward_movement": "downward",
    "possible_continuation_decline": "downward",
    "possible_sideways_movement": "sideways",
}


def _invalidation_conditions(event_type: str, threshold_percent: float | None) -> list[dict]:
    hint = _DIRECTION_BY_TYPE.get(event_type)
    conditions = []
    if threshold_percent is not None and hint == "upward":
        conditions.append({
            "type": "adverse_move_percent",
            "threshold_percent": -1.5 * threshold_percent,
            "description": "Return from forecast base falls below -1.5× the outcome threshold.",
        })
    elif threshold_percent is not None and hint == "downward":
        conditions.append({
            "type": "adverse_move_percent",
            "threshold_percent": 1.5 * threshold_percent,
            "description": "Return from forecast base rises above +1.5× the outcome threshold.",
        })
    elif threshold_percent is not None and hint == "sideways":
        conditions.append({
            "type": "breakout_move_percent",
            "threshold_percent": 1.5 * threshold_percent,
            "description": "|Return| from base exceeds 1.5× threshold (sideways premise broken).",
        })
    conditions.append({
        "type": "expiry",
        "description": "Forecast expires unresolved if its horizon passes without observations.",
    })
    return conditions


class EventForecaster:
    def __init__(self, store: EventStore, engine: ProbabilityEngine, dataset_hash: str | None,
                 model_version: str = MODEL_VERSION) -> None:
        self.store = store
        self.engine = engine
        self.dataset_hash = dataset_hash
        self.model_version = model_version

    def forecast(self, detection: dict, t: int, ts: int, base_close: float,
                 horizons: list[str] | None = None) -> list[dict]:
        """Create one immutable event per horizon for a detection."""
        horizons = horizons or ["1h", "4h", "24h", "1w"]
        created = []
        for horizon in horizons:
            query = self.engine.query(t, horizon)
            probs = query.get("probabilities")
            threshold = query.get("threshold_percent")
            forecast = {
                "horizon": horizon,
                "horizon_bars": self.engine.horizons[horizon],
                "direction_probabilities": probs,  # null when insufficient evidence
                "expected_change_percent": query.get("expected_change_percent"),
                "change_range_percent": query.get("change_range_percent"),
                "outcome_threshold_percent": threshold,
                "uncertainty": "ok" if probs else "insufficient_evidence",
                "bucket": query.get("bucket"),
                "based_on_resolved_samples": query.get("sample_count"),
                "direction_hint": detection.get("direction_hint"),
                "evidence_summary": [e.get("description") for e in detection.get("evidence", [])],
            }
            event = self.store.create_event(
                asset_id=detection["asset_id"],
                event_type=detection["event_type"],
                created_at_ts=int(ts),
                bar_index=int(t),
                base_close=float(base_close),
                horizon=horizon,
                horizon_bars=int(self.engine.horizons[horizon]),
                forecast=forecast,
                evidence=detection.get("evidence", []),
                invalidation_conditions=_invalidation_conditions(detection["event_type"], threshold),
                model_version=self.model_version,
                dataset_hash=self.dataset_hash,
            )
            created.append(event)
        return created
