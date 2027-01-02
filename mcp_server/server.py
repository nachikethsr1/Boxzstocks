"""Read-only MCP server for STOCKMIND AI market data.

Tools (all read-only, structured JSON — never screenshots):

  get_market_snapshot(symbol?, timeframe?)
  get_candles(symbol, timeframe?, limit?)
  get_historical_range(symbol, timeframe, start_ts, end_ts)
  get_indicator_values(symbol, timeframe?, indicators?, at_ts?)
  get_replay_status()
  get_data_quality_report(symbol?, timeframe?)

Transport: stdio by default (standard MCP client usage), or
``--transport streamable-http --port 8788``. The server shares the exact
backend of the dashboard REST API: same SQLite store, same service layer,
same replay sidecar status file.

Run:
  python3 -m mcp_server.server [--db data/store/market.db]
      [--transport stdio|streamable-http] [--host 0.0.0.0] [--port 8788]
"""

from __future__ import annotations

import argparse
import os

from asset_intelligence.service import AssetIntelligenceService
from cross_asset_intelligence.service import CrossAssetService
from data.service import MarketDataService
from decision_engine.service import DecisionIntelligenceService
from intelligence.registry import ModelRegistry
from research_engine.service import ResearchService
from mcp_server.asset_tools import AssetIntelligenceTools
from mcp_server.cross_tools import CrossAssetTools
from mcp_server.decision_tools import DecisionTools
from mcp_server.intelligence_tools import IntelligenceTools
from mcp_server.research_tools import ResearchTools
from mcp_server.tools import MarketDataTools

try:  # mcp >= 2 renamed FastMCP to MCPServer
    from mcp.server.mcpserver import MCPServer as _ServerBase
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _ServerBase  # type: ignore[no-redef]

TOOL_NAMES = (
    "get_market_snapshot",
    "get_candles",
    "get_historical_range",
    "get_indicator_values",
    "get_replay_status",
    "get_data_quality_report",
)

INTELLIGENCE_TOOL_NAMES = (
    "get_model_info",
    "get_prediction_report",
    "get_evaluation_metrics",
    "compare_model_versions",
    "get_uncertainty_report",
    "get_regime_analysis",
)

ASSET_TOOL_NAMES = (
    "list_supported_assets",
    "get_asset_profile",
    "get_asset_statistics",
    "get_asset_patterns",
    "get_asset_research",
    "get_active_events",
    "get_event_details",
    "get_forecast_history",
    "get_event_evaluation",
    "get_synthetic_dataset_info",
)

CROSS_ASSET_TOOL_NAMES = (
    "get_correlation_matrix",
    "get_pairwise_correlation",
    "get_rolling_correlation",
    "get_asset_similarity",
    "get_asset_neighbours",
    "get_asset_clusters",
    "get_cluster_details",
    "get_market_overview",
    "get_market_regime",
    "get_cross_asset_events",
    "get_cross_asset_event_details",
    "get_cross_asset_experiment_results",
)

RESEARCH_TOOL_NAMES = (
    "list_research_instruments",
    "get_instrument_profile",
    "get_data_availability",
    "get_historical_candles",
    "get_feature_series",
    "get_research_data_quality",
    "list_research_strategies",
    "get_backtest_results",
    "compare_backtests",
    "get_risk_report",
    "get_model_evaluation",
    "ask_research_analyst",
    "get_virtual_portfolio",
)
DECISION_TOOL_NAMES = (
    "get_current_observation_state",
    "get_feature_snapshot",
    "get_latest_research_decision",
    "get_decision_history",
    "get_scenario_analysis",
    "get_decision_explanation",
    "get_decision_replay_status",
    "get_decision_evaluation_report",
    "get_decision_model_policy_info",
    "get_data_freshness_quality",
)

def build_server(
    db_path: str,
    replay_state_path: str | None = None,
    registry_path: str | None = None,
):
    """Construct the MCP server with all read-only tools registered
    (6 market-data tools from V1.1 + 6 intelligence tools from V1.2)."""
    readonly = os.path.isfile(db_path)
    service = MarketDataService(db_path, replay_state_path=replay_state_path, readonly=readonly)
    tools = MarketDataTools(service)
    intelligence = IntelligenceTools(ModelRegistry(registry_path) if registry_path else ModelRegistry())
    asset_service = AssetIntelligenceService(db_path=db_path)
    asset_tools = AssetIntelligenceTools(asset_service)
    cross_service = CrossAssetService(db_path=db_path)
    cross_tools = CrossAssetTools(cross_service)
    research_service = ResearchService(db_path=db_path, cross_service=cross_service)
    research_tools = ResearchTools(research_service)
    decision_service = DecisionIntelligenceService(db_path=db_path)
    decision_tools = DecisionTools(decision_service)
    server = _ServerBase(
        "stockmind-market-data",
        instructions=(
            "Read-only access to STOCKMIND AI fictional/historical educational "
            "market data (candles, ticks-derived bars, indicators, replay status, "
            "data-quality reports). All symbols in the default dataset are "
            "fictional. Data is never fabricated to fill gaps."
        ),
    )
    try:
        register = server.tool(structured_output=True)
    except TypeError:  # mcp 1.x FastMCP tool(): dicts are returned as JSON content
        register = server.tool()
    register(tools.get_market_snapshot)
    register(tools.get_candles)
    register(tools.get_historical_range)
    register(tools.get_indicator_values)
    register(tools.get_replay_status)
    register(tools.get_data_quality_report)
    register(intelligence.get_model_info)
    register(intelligence.get_prediction_report)
    register(intelligence.get_evaluation_metrics)
    register(intelligence.compare_model_versions)
    register(intelligence.get_uncertainty_report)
    register(intelligence.get_regime_analysis)
    register(asset_tools.list_supported_assets)
    register(asset_tools.get_asset_profile)
    register(asset_tools.get_asset_statistics)
    register(asset_tools.get_asset_patterns)
    register(asset_tools.get_asset_research)
    register(asset_tools.get_active_events)
    register(asset_tools.get_event_details)
    register(asset_tools.get_forecast_history)
    register(asset_tools.get_event_evaluation)
    register(asset_tools.get_synthetic_dataset_info)
    register(cross_tools.get_correlation_matrix)
    register(cross_tools.get_pairwise_correlation)
    register(cross_tools.get_rolling_correlation)
    register(cross_tools.get_asset_similarity)
    register(cross_tools.get_asset_neighbours)
    register(cross_tools.get_asset_clusters)
    register(cross_tools.get_cluster_details)
    register(cross_tools.get_market_overview)
    register(cross_tools.get_market_regime)
    register(cross_tools.get_cross_asset_events)
    register(cross_tools.get_cross_asset_event_details)
    register(cross_tools.get_cross_asset_experiment_results)
    register(research_tools.list_research_instruments)
    register(research_tools.get_instrument_profile)
    register(research_tools.get_data_availability)
    register(research_tools.get_historical_candles)
    register(research_tools.get_feature_series)
    register(research_tools.get_research_data_quality)
    register(research_tools.list_research_strategies)
    register(research_tools.get_backtest_results)
    register(research_tools.compare_backtests)
    register(research_tools.get_risk_report)
    register(research_tools.get_model_evaluation)
    register(research_tools.ask_research_analyst)
    register(research_tools.get_virtual_portfolio)
    register(decision_tools.get_current_observation_state)
    register(decision_tools.get_feature_snapshot)
    register(decision_tools.get_latest_research_decision)
    register(decision_tools.get_decision_history)
    register(decision_tools.get_scenario_analysis)
    register(decision_tools.get_decision_explanation)
    register(decision_tools.get_decision_replay_status)
    register(decision_tools.get_decision_evaluation_report)
    register(decision_tools.get_decision_model_policy_info)
    register(decision_tools.get_data_freshness_quality)
    return server, tools


def main() -> int:
    parser = argparse.ArgumentParser(description="STOCKMIND read-only MCP server")
    parser.add_argument("--db", default=os.environ.get("STOCKMIND_MARKET_DB", "data/store/market.db"))
    parser.add_argument("--registry", default=os.environ.get("STOCKMIND_REGISTRY", None))
    parser.add_argument("--replay-state", default=None)
    parser.add_argument("--transport", choices=("stdio", "streamable-http"), default="stdio")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8788)
    args = parser.parse_args()

    server, _ = build_server(args.db, replay_state_path=args.replay_state, registry_path=args.registry)
    if args.transport == "stdio":
        server.run(transport="stdio")
    else:
        try:
            server.run(transport="streamable-http", host=args.host, port=args.port)
        except TypeError:
            server.settings.host = args.host  # mcp 1.x FastMCP
            server.settings.port = args.port
            server.run(transport="streamable-http")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
