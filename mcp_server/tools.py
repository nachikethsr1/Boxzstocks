"""Pure tool implementations behind the MCP server (transport-agnostic).

Every function returns structured JSON-compatible dicts and never raises
for expected bad-input/empty-database conditions — errors are returned as
``{"error": "..."}`` payloads. The MCP server registers these bound methods
as tools; unit tests exercise them directly without any MCP transport.
"""

from __future__ import annotations

from data.service import DEFAULT_TIMEFRAME, MarketDataService


class MarketDataTools:
    """Read-only market-data tools over a shared MarketDataService."""

    def __init__(self, service: MarketDataService) -> None:
        self.service = service

    def _guard(self, fn):
        try:
            return fn()
        except (ValueError, FileNotFoundError) as exc:
            return {"error": str(exc)}

    def get_market_snapshot(
        self, symbol: str | None = None, timeframe: str = DEFAULT_TIMEFRAME
    ) -> dict:
        """Latest candle per symbol (or one symbol) with change vs previous bar."""
        return self._guard(lambda: self.service.snapshot(symbol=symbol, timeframe=timeframe))

    def get_candles(
        self, symbol: str, timeframe: str = DEFAULT_TIMEFRAME, limit: int = 200
    ) -> dict:
        """Most recent ``limit`` candles for a symbol/timeframe, chronological."""
        return self._guard(
            lambda: self.service.candles(symbol=symbol, timeframe=timeframe, limit=int(limit))
        )

    def get_historical_range(
        self, symbol: str, timeframe: str, start_ts: int, end_ts: int
    ) -> dict:
        """All candles with bar start in [start_ts, end_ts] (gaps stay absent)."""
        return self._guard(
            lambda: self.service.historical_range(
                symbol=symbol, timeframe=timeframe,
                start_ts=int(start_ts), end_ts=int(end_ts),
            )
        )

    def get_indicator_values(
        self,
        symbol: str,
        timeframe: str = DEFAULT_TIMEFRAME,
        indicators: list[str] | None = None,
        at_ts: int | None = None,
    ) -> dict:
        """Latest SMA10/SMA30/EMA12/EMA26/RSI14 values (+ tail series).

        Definitions match the C++ engine and Python feature layer."""
        return self._guard(
            lambda: self.service.indicator_values(
                symbol=symbol, timeframe=timeframe, names=indicators, at_ts=at_ts
            )
        )

    def get_replay_status(self) -> dict:
        """Current deterministic replay session status (shared with dashboard)."""
        return self._guard(lambda: self.service.replay_status())

    def get_data_quality_report(
        self, symbol: str | None = None, timeframe: str = DEFAULT_TIMEFRAME
    ) -> dict:
        """Per-symbol coverage/gap/quality report. Missing bars are listed,
        never fabricated."""
        return self._guard(
            lambda: self.service.quality_report(symbol=symbol, timeframe=timeframe)
        )
