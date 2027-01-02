"""Observation / event model + processor (V1.6 §3, Stage 1).

An *observation* is any new piece of market information with provenance:
a trade tick, a quote, a candle bar (historical replay / synthetic), or a
user-imported bar. Every observation carries instrument, source, event and
receive timestamps, price/quote fields, and a data-quality status.

The processor classifies each incoming observation relative to the previous
one for the same instrument:

- ``new`` — genuinely new information (new event time, price may have moved)
- ``unchanged`` — new event time but identical price (markets often don't move)
- ``stale`` — receive time lags event time beyond the configurable
  ``stale_after_seconds`` (never treated as a fresh market event)
- ``gap_missing`` — event-time gap beyond one step within the same UTC day
- ``market_closed`` — gap spanning a UTC midnight (session break heuristic
  for intraday series; documented, calendar not configured)

Repeated decisions are never generated merely because time passes: callers
evaluate decisions only on ``new`` observations (configurable).
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from data.timeframes import timeframe_seconds

KIND_NEW = "new"
KIND_UNCHANGED = "unchanged_price"
KIND_STALE = "stale"
KIND_MISSING = "missing_observation_gap"
KIND_CLOSED = "market_closed_period"

DEFAULT_CONFIG = {
    "stale_after_seconds": None,   # None → 2 × timeframe step
    "evaluate_on": ["new"],        # observation kinds that trigger evaluation
    "session_gap": "utc_midnight",  # documented heuristic (no exchange calendar configured)
}


def observation_id(instrument: str, source: str, event_ts: int, price: float, seq: int) -> str:
    key = f"{instrument}|{source}|{event_ts}|{price:.10f}|{seq}"
    return "OBS_" + hashlib.sha256(key.encode()).hexdigest()[:16].upper()


def make_observation(instrument: str, source: str, event_ts: int, price: float,
                     receive_ts: int | None = None, kind: str = "candle",
                     volume: float | None = None, bid: float | None = None,
                     ask: float | None = None, quality: str = "observed",
                     provenance: dict | None = None, seq: int = 0) -> dict:
    return {
        "observation_id": observation_id(instrument, source, event_ts, price, seq),
        "instrument": instrument,
        "source": source,
        "kind": kind,
        "event_ts": int(event_ts),
        "receive_ts": int(receive_ts if receive_ts is not None else event_ts),
        "price": float(price),
        "volume": float(volume) if volume is not None else None,
        "bid": float(bid) if bid is not None else None,
        "ask": float(ask) if ask is not None else None,
        "quality": quality,
        "provenance": provenance or {},
    }


def observation_from_candle(candle: dict, seq: int = 0, receive_ts: int | None = None) -> dict:
    return make_observation(
        instrument=candle["symbol"], source=f"candle:{candle.get('source', 'unknown')}",
        event_ts=int(candle["ts"]), price=float(candle["close"]),
        receive_ts=receive_ts, kind="candle", volume=float(candle.get("volume") or 0),
        quality=str(candle.get("quality", "observed")),
        provenance={"timeframe": candle.get("timeframe"), "open": candle.get("open"),
                    "high": candle.get("high"), "low": candle.get("low"),
                    "candle_source": candle.get("source")},
        seq=seq,
    )


class ObservationProcessor:
    """Stateful per-instrument classifier. Feed observations in event order."""

    def __init__(self, timeframe: str = "5m", config: dict | None = None) -> None:
        self.timeframe = timeframe
        self.step = timeframe_seconds(timeframe)
        merged = dict(DEFAULT_CONFIG)
        merged.update(config or {})
        if merged["stale_after_seconds"] is None:
            merged["stale_after_seconds"] = 2 * self.step
        if float(merged["stale_after_seconds"]) < 0:
            raise ValueError("stale_after_seconds must be >= 0")
        self.config = merged
        self._last: dict[str, dict] = {}
        self._seq: dict[str, int] = {}

    def classify(self, obs: dict) -> dict:
        """Return a copy annotated with classification + freshness fields."""
        out = dict(obs)
        inst = obs["instrument"]
        prev = self._last.get(inst)
        lag = int(obs["receive_ts"]) - int(obs["event_ts"])
        out["receive_lag_s"] = lag
        out["stale_after_s"] = self.config["stale_after_seconds"]
        classification = KIND_NEW
        gap_s = None
        if lag > float(self.config["stale_after_seconds"]):
            classification = KIND_STALE
        elif prev is not None:
            gap_s = int(obs["event_ts"]) - int(prev["event_ts"])
            crosses_midnight = (
                datetime.fromtimestamp(int(prev["event_ts"]), tz=timezone.utc).date()
                != datetime.fromtimestamp(int(obs["event_ts"]), tz=timezone.utc).date()
            )
            if gap_s > self.step:
                if crosses_midnight and self.config["session_gap"] == "utc_midnight" and self.timeframe != "1d":
                    classification = KIND_CLOSED
                else:
                    classification = KIND_MISSING
            elif float(obs["price"]) == float(prev["price"]) and gap_s == self.step:
                classification = KIND_UNCHANGED
            elif gap_s <= 0:
                classification = KIND_STALE  # duplicate/out-of-order delivery is not fresh news
        out["classification"] = classification
        out["gap_s"] = gap_s
        out["previous_price"] = float(prev["price"]) if prev else None
        out["price_change"] = (float(obs["price"]) - float(prev["price"])) if prev else None
        out["evaluate"] = classification in self.config["evaluate_on"]
        # V1.9 D10: per-instrument state advances MONOTONICALLY in event time.
        # A stale/out-of-order/duplicate delivery is classified (above) but
        # must not regress _last — otherwise the NEXT in-order observation
        # computes its gap against the late bar and freshness() reports the
        # late bar as the most recent information.
        if prev is None or int(obs["event_ts"]) > int(prev["event_ts"]):
            self._last[inst] = obs
        return out

    def ingest(self, observations: list[dict]) -> list[dict]:
        return [self.classify(o) for o in observations]

    def last(self, instrument: str) -> dict | None:
        return self._last.get(instrument)

    def freshness(self, instrument: str, now_ts: int) -> dict:
        last = self._last.get(instrument)
        if last is None:
            return {"instrument": instrument, "status": "no_observations", "last_event_ts": None}
        age = int(now_ts) - int(last["event_ts"])
        stale = age > float(self.config["stale_after_seconds"])
        return {
            "instrument": instrument,
            "status": "stale" if stale else "fresh",
            "last_event_ts": int(last["event_ts"]),
            "last_receive_ts": int(last["receive_ts"]),
            "age_s_at_query": age,
            "stale_after_s": self.config["stale_after_seconds"],
            "last_classification": last.get("classification", "new"),
            "last_price": float(last["price"]),
            "source": last.get("source"),
            "quality": last.get("quality"),
            "note": "Stale data is reported as stale — never treated as a fresh market event.",
        }
