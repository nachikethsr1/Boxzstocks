"""Deterministic historical session replay.

A ``ReplaySession`` walks a fixed, ordered list of observations (ticks or
candles). The control operations — play/pause, speed, step, seek, reset —
are fully deterministic: the same item list plus the same sequence of
control calls always emits the same item sequence (verifiable via the
running SHA-256 ``emission_hash``). Wall-clock pacing only decides *when*
``advance`` is called, never *what* is emitted or in which order. Missing
observations are absent from the item list by construction — replay never
fabricates them.
"""

from __future__ import annotations

import hashlib
import json


def _canonical(item: dict) -> str:
    return json.dumps(item, sort_keys=True, separators=(",", ":"))


class ReplaySession:
    def __init__(
        self,
        items: list[dict],
        symbol: str,
        timeframe: str,
        mode: str = "candles",
    ) -> None:
        if mode not in ("candles", "ticks"):
            raise ValueError(f"unsupported replay mode {mode!r}")
        self.items = list(items)
        self.symbol = symbol
        self.timeframe = timeframe
        self.mode = mode
        self.dataset_hash = hashlib.sha256(
            "\n".join(_canonical(i) for i in self.items).encode("utf-8")
        ).hexdigest()
        self.speed = 1.0  # items per second of (virtual) elapsed time
        self.playing = False
        self.cursor = 0  # number of items emitted so far
        self._carry = 0.0  # fractional item accumulator for advance()
        self._emission_hasher = hashlib.sha256()

    # -- transport controls ----------------------------------------------

    def play(self) -> None:
        if self.cursor < len(self.items):
            self.playing = True

    def pause(self) -> None:
        self.playing = False

    def set_speed(self, items_per_second: float) -> None:
        if items_per_second <= 0:
            raise ValueError("speed must be > 0 items/second")
        self.speed = float(items_per_second)

    def reset(self) -> None:
        self.cursor = 0
        self._carry = 0.0
        self.playing = False
        self._emission_hasher = hashlib.sha256()

    def seek(self, index: int) -> list[dict]:
        """Jump the cursor to ``index`` (clamped). Returns items in [old, new)
        when seeking forward, [] when seeking backward. The emission hash is
        recomputed from the full prefix so determinism checks stay valid."""
        target = max(0, min(int(index), len(self.items)))
        emitted: list[dict] = []
        if target > self.cursor:
            emitted = self.items[self.cursor : target]
            for item in emitted:
                self._emission_hasher.update((_canonical(item) + "\n").encode("utf-8"))
        elif target < self.cursor:
            self._emission_hasher = hashlib.sha256()
            for item in self.items[:target]:
                self._emission_hasher.update((_canonical(item) + "\n").encode("utf-8"))
        self.cursor = target
        self._carry = 0.0
        if self.cursor >= len(self.items):
            self.playing = False
        return emitted

    # -- emission ----------------------------------------------------------

    def step(self, count: int = 1) -> list[dict]:
        """Manually emit the next ``count`` items (works playing or paused)."""
        if count < 0:
            raise ValueError("step count must be >= 0")
        return self._emit(int(count))

    def advance(self, elapsed_seconds: float) -> list[dict]:
        """Emit items for virtual elapsed time at the current speed.

        No-op while paused. Fractional items accumulate in ``_carry`` so
        repeated calls are exactly reproducible.
        """
        if elapsed_seconds < 0:
            raise ValueError("elapsed_seconds must be >= 0")
        if not self.playing:
            return []
        self._carry += float(elapsed_seconds) * self.speed
        n = int(self._carry)
        self._carry -= n
        if n <= 0:
            return []
        return self._emit(n)

    def peek(self, count: int = 1) -> list[dict]:
        """Next ``count`` items without emitting them."""
        return self.items[self.cursor : self.cursor + max(0, int(count))]

    def _emit(self, count: int) -> list[dict]:
        end = min(self.cursor + count, len(self.items))
        emitted = self.items[self.cursor : end]
        for item in emitted:
            self._emission_hasher.update((_canonical(item) + "\n").encode("utf-8"))
        self.cursor = end
        if self.cursor >= len(self.items):
            self.playing = False
            self._carry = 0.0
        return list(emitted)

    # -- status ------------------------------------------------------------

    @property
    def emission_hash(self) -> str:
        return self._emission_hasher.hexdigest()

    @property
    def finished(self) -> bool:
        return self.cursor >= len(self.items)

    def visible(self) -> list[dict]:
        """Items emitted so far (the chart-reveal prefix)."""
        return list(self.items[: self.cursor])

    def status(self) -> dict:
        return {
            "initialized": True,
            "mode": self.mode,
            "symbol": self.symbol,
            "timeframe": self.timeframe,
            "total": len(self.items),
            "emitted": self.cursor,
            "remaining": len(self.items) - self.cursor,
            "playing": self.playing,
            "finished": self.finished,
            "speed_items_per_second": self.speed,
            "dataset_hash": self.dataset_hash,
            "emission_hash": self.emission_hash,
        }
