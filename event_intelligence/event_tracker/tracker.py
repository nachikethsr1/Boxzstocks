"""Event tracker: lifecycle monitoring -> developing -> resolved/invalidated/expired.

Only ``status`` (and the append-only resolution row) ever changes after
creation. The stored forecast/evidence/thresholds are immutable, so no
outcome information can leak back into a historical forecast.
"""

from __future__ import annotations

import numpy as np

from event_intelligence.event_memory.store import EventStore


class EventTracker:
    def __init__(self, store: EventStore) -> None:
        self.store = store
        self._active: dict[str, list[dict]] = {}  # asset_id -> event dicts (with horizon_bars attached)

    def load_active(self, asset_id: str) -> list[dict]:
        events = self.store.active_events(asset_id)
        self._active[asset_id] = events
        return events

    def register(self, event: dict) -> None:
        self._active.setdefault(event["asset_id"], []).append(event)

    @staticmethod
    def _outcome(actual_return_percent: float, threshold_percent: float) -> str:
        if actual_return_percent > threshold_percent:
            return "upward"
        if actual_return_percent < -threshold_percent:
            return "downward"
        return "sideways"

    @staticmethod
    def _predicted_class(event: dict) -> str | None:
        probs = event["forecast"].get("direction_probabilities")
        if probs:
            return max(probs.items(), key=lambda kv: kv[1])[0]
        hint = event["forecast"].get("direction_hint")
        return hint if hint in ("upward", "downward", "sideways") else None

    def _check_invalidation(self, event: dict, closes_since_base: np.ndarray) -> bool:
        threshold = event["forecast"].get("outcome_threshold_percent")
        if threshold is None or len(closes_since_base) == 0:
            return False
        rets_pct = (closes_since_base / event["base_close"] - 1.0) * 100.0
        hint = event["forecast"].get("direction_hint")
        if hint == "upward" and float(rets_pct.min()) < -1.5 * threshold:
            return True
        if hint == "downward" and float(rets_pct.max()) > 1.5 * threshold:
            return True
        if hint == "sideways" and float(np.abs(rets_pct).max()) > 1.5 * threshold:
            return True
        return False

    def process_bar(self, asset_id: str, bar_index: int, ts: int, closes: np.ndarray) -> list[dict]:
        """Advance all active events for one asset to ``bar_index``.

        ``closes`` is the full close history up to and including bar_index
        (causal prefix). Returns events whose status changed this bar.
        """
        active = self._active.get(asset_id)
        if active is None:
            active = self.load_active(asset_id)
        changed = []
        remaining = []
        for event in active:
            horizon_bars = int(event["forecast"]["horizon_bars"])
            elapsed = bar_index - int(event["bar_index"])
            if elapsed <= 0:
                remaining.append(event)
                continue
            threshold = event["forecast"].get("outcome_threshold_percent")
            path = closes[int(event["bar_index"]) : bar_index + 1]
            if threshold is not None and self._check_invalidation(event, path):
                self.store.set_status(event["event_id"], "invalidated")
                event["status"] = "invalidated"
                changed.append(event)
                continue
            if elapsed >= horizon_bars:
                actual_pct = float((closes[bar_index] / event["base_close"] - 1.0) * 100.0)
                if threshold is None:
                    outcome, correct = None, None
                    note = "Insufficient-evidence forecast: outcome recorded for reference only."
                else:
                    outcome = self._outcome(actual_pct, float(threshold))
                    predicted = self._predicted_class(event)
                    correct = (predicted == outcome) if predicted is not None else None
                    note = None
                self.store.record_resolution(event["event_id"], int(ts), actual_pct, outcome, correct, note)
                event["status"] = "resolved"
                changed.append(event)
                continue
            if elapsed * 2 >= horizon_bars and event["status"] == "monitoring":
                self.store.set_status(event["event_id"], "developing")
                event["status"] = "developing"
                changed.append(event)
            remaining.append(event)
        self._active[asset_id] = remaining
        return changed

    def expire_remaining(self, asset_id: str) -> list[dict]:
        """Mark all still-active events expired (data ended before horizon)."""
        expired = []
        for event in self._active.get(asset_id, []):
            self.store.set_status(event["event_id"], "expired")
            event["status"] = "expired"
            expired.append(event)
        self._active[asset_id] = []
        return expired
