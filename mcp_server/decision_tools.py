"""Read-only MCP tools for the V1.6 decision intelligence engine.

All tools delegate to the shared ``DecisionIntelligenceService`` (same
backend as REST /api/v16/*) and never mutate state: live previews are
computed, not persisted; replay *execution* is a REST-only simulation
action. No transaction-execution tools exist.
"""

from __future__ import annotations


class DecisionTools:
    def __init__(self, service) -> None:
        self.service = service

    def _guard(self, fn):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 - structured error surface
            return {"error": str(exc)}

    def get_current_observation_state(self, symbol: str, timeframe: str = "5m") -> dict:
        """Current simulated decision state + observation freshness."""
        return self._guard(lambda: self.service.current_state(symbol, timeframe))

    def get_feature_snapshot(self, symbol: str, timeframe: str = "5m", ts: int | None = None) -> dict:
        """Causal feature snapshot at the latest bar (or at ts)."""
        return self._guard(lambda: self.service.feature_snapshot(symbol, timeframe, ts))

    def get_latest_research_decision(self, symbol: str, timeframe: str = "5m") -> dict:
        """Latest stored decision, or a live (unpersisted) preview if none."""
        return self._guard(lambda: self.service.latest_decision(symbol, timeframe))

    def get_decision_history(self, symbol: str | None = None, decision: str | None = None,
                             limit: int = 50) -> dict:
        """Append-only decision history (BUY/SELL/HOLD/WAIT are research labels)."""
        return self._guard(lambda: self.service.decision_history(symbol, decision, limit))

    def get_scenario_analysis(self, symbol: str, timeframe: str = "5m", horizon: int = 12) -> dict:
        """Empirical scenario probabilities at the latest bar."""
        return self._guard(lambda: self.service.scenario_analysis(symbol, timeframe, horizon))

    def get_decision_explanation(self, decision_id: str) -> dict:
        """Stored explanation (observed/changed/why/invalidation) for a decision."""
        def _one():
            rec = self.service.get_decision(decision_id)
            return {"decision_id": decision_id, "decision": rec["decision"],
                    "explanation": rec.get("explanation"), "evaluations": rec.get("evaluations")}

        return self._guard(_one)

    def get_decision_replay_status(self, symbol: str | None = None) -> dict:
        """Latest replay run + decision table counts."""
        return self._guard(lambda: self.service.replay_status(symbol))

    def get_decision_evaluation_report(self, symbol: str | None = None) -> dict:
        """Calibration/accuracy/accounting from the latest stored replay."""
        return self._guard(lambda: self.service.evaluation_report(symbol))

    def get_decision_model_policy_info(self) -> dict:
        """Registered policies + ML comparison summary (baselines included)."""
        return self._guard(lambda: self.service.model_policy_info())

    def get_data_freshness_quality(self, symbol: str, timeframe: str = "5m") -> dict:
        """Data-quality report + observation freshness classification."""
        return self._guard(lambda: self.service.freshness_quality(symbol, timeframe))
