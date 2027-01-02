# MCP Tools (47 total, all read-only)

Server: `python3 -m mcp_server.server` (stdio default; `--transport
streamable-http --port 8788`). Every tool returns structured JSON; failures
are `{"error": "..."}`. No tool mutates state, executes SQL, or places
orders. REST and MCP share the same service backends.

## V1.1 market data (6)
`get_market_snapshot`, `get_candles`, `get_historical_range`,
`get_indicator_values`, `get_replay_status`, `get_data_quality_report`.

## V1.2 intelligence (6)
`get_model_info`, `get_prediction_report`, `get_evaluation_metrics`,
`compare_model_versions`, `get_uncertainty_report`, `get_regime_analysis`.

## V1.3 asset intelligence (10)
`list_supported_assets`, `get_asset_profile`, `get_asset_statistics`,
`get_asset_patterns`, `get_asset_research`, `get_active_events`,
`get_event_details`, `get_forecast_history`, `get_event_evaluation`,
`get_synthetic_dataset_info`.

## V1.4 cross-asset (12)
`get_correlation_matrix`, `get_pairwise_correlation`, `get_rolling_correlation`,
`get_asset_similarity`, `get_asset_neighbours`, `get_asset_clusters`,
`get_cluster_details`, `get_market_overview`, `get_market_regime`,
`get_cross_asset_events`, `get_cross_asset_event_details`,
`get_cross_asset_experiment_results`.

## V1.5 research (13) — new
| Tool | Purpose |
| --- | --- |
| `list_research_instruments` | instrument registry + availability |
| `get_instrument_profile` | one instrument (research subject, not advice) |
| `get_data_availability` | actual stored bars per timeframe |
| `get_historical_candles` | stored candles, limit/start/end (missing = absent) |
| `get_feature_series` | causal features with documented definitions |
| `get_research_data_quality` | quality checks (valid/warning/invalid/missing/unverified) |
| `list_research_strategies` | strategy library metadata |
| `get_backtest_results` | stored backtest by id, or list by strategy/symbol |
| `compare_backtests` | compare stored backtests (verify dataset hashes) |
| `get_risk_report` | risk metrics + assumptions for a backtest |
| `get_model_evaluation` | stored ML comparisons incl. baselines |
| `ask_research_analyst` | evidence-based answer with citations (computed, NOT persisted — read-only) |
| `get_virtual_portfolio` | simulated portfolio summary for a backtest |

Result sizes are bounded (candle/feature limits, backtest summaries).
Parameters are validated by the shared service layer; invalid input yields
structured errors, never tracebacks.

## V1.6 — Decision intelligence tools (10, read-only; 57 total)

All delegate to the shared `DecisionIntelligenceService` (same backend as
REST `/api/v16/*`). Replay *execution* is REST-only; these tools never
mutate state and no transaction-execution tool exists.

| Tool | Purpose |
|---|---|
| `get_current_observation_state` | Simulated state + freshness classification |
| `get_feature_snapshot` | Causal snapshot at latest bar (or ts) |
| `get_latest_research_decision` | Stored latest decision or live preview |
| `get_decision_history` | Append-only history (research labels) |
| `get_scenario_analysis` | Empirical scenario probabilities |
| `get_decision_explanation` | Stored explanation + evaluations for a DEC id |
| `get_decision_replay_status` | Latest replay + decision table counts |
| `get_decision_evaluation_report` | Calibration/accuracy/accounting report |
| `get_decision_model_policy_info` | Policies + ML baseline comparisons |
| `get_data_freshness_quality` | Quality report + freshness classification |
