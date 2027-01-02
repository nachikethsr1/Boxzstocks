"""Read-only MCP tools for the V1.5 research engine.

All tools delegate to the shared ``ResearchService`` (the same backend as
REST /api/v15/*) and return structured JSON. Failures are returned as
``{"error": "..."}`` — tools never raise into the protocol layer and never
mutate anything: backtest *execution* is a REST-only simulation action;
MCP can only read stored results, instruments, features, quality, risk
reports and analyst answers.
"""

from __future__ import annotations


class ResearchTools:
    def __init__(self, service) -> None:
        self.service = service

    def _guard(self, fn):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 - structured error surface
            return {"error": str(exc)}

    def list_research_instruments(self) -> dict:
        """List the instrument registry with stored-data availability."""
        return self._guard(lambda: self.service.list_instruments())

    def get_instrument_profile(self, instrument_id: str) -> dict:
        """Instrument profile: identity, availability, provenance labels."""
        return self._guard(lambda: self.service.get_instrument(instrument_id))

    def get_data_availability(self, symbol: str) -> dict:
        """Actual stored bar counts/ranges per timeframe for a symbol."""
        return self._guard(lambda: self.service.data_availability(symbol))

    def get_historical_candles(self, symbol: str, timeframe: str = "5m", limit: int = 500,
                               start_ts: int | None = None, end_ts: int | None = None) -> dict:
        """Stored historical candles (paginated by limit; missing bars absent)."""
        return self._guard(lambda: self.service.get_candles_page(
            symbol, timeframe, limit=limit, start_ts=start_ts, end_ts=end_ts))

    def get_feature_series(self, symbol: str, timeframe: str = "5m", names: list[str] | None = None,
                           limit: int = 500) -> dict:
        """Causal feature/indicator series with documented definitions."""
        return self._guard(lambda: self.service.get_feature_series(
            symbol, timeframe, names=names, limit=limit))

    def get_research_data_quality(self, symbol: str, timeframe: str = "5m") -> dict:
        """Data-quality report (valid/warning/invalid/missing/unverified)."""
        return self._guard(lambda: self.service.get_data_quality(symbol, timeframe, record=False))

    def list_research_strategies(self) -> dict:
        """Strategy library metadata (experimental research rules)."""
        return self._guard(lambda: self.service.list_strategies())

    def get_backtest_results(self, backtest_id: str | None = None, strategy_id: str | None = None,
                             symbol: str | None = None, limit: int = 20) -> dict:
        """Stored simulated backtest results (single by id, or listed)."""
        if backtest_id:
            return self._guard(lambda: self.service.get_backtest(backtest_id))
        return self._guard(lambda: self.service.list_backtests(strategy_id, symbol, limit))

    def compare_backtests(self, backtest_ids: list[str]) -> dict:
        """Compare stored backtests (check dataset hashes before comparing)."""
        return self._guard(lambda: self.service.compare_backtests(backtest_ids))

    def get_risk_report(self, backtest_id: str) -> dict:
        """Risk metrics for a stored backtest, with documented assumptions."""
        return self._guard(lambda: self.service.get_risk_report(backtest_id))

    def get_model_evaluation(self, limit: int = 5) -> dict:
        """Stored ML model-comparison evaluations (baselines included)."""
        return self._guard(lambda: self.service.list_model_evaluations(limit))

    def ask_research_analyst(self, question: str) -> dict:
        """Evidence-based answer from stored research records, with citations.
        Read-only: the answer is computed from stored evidence, not persisted."""
        return self._guard(lambda: self.service.ask_analyst(question, persist=False))

    def get_virtual_portfolio(self, backtest_id: str) -> dict:
        """Simulated virtual research portfolio summary for a backtest."""
        return self._guard(lambda: self.service.virtual_portfolio_summary(backtest_id))
