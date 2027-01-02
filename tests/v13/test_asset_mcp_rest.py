"""V1.3 shared backend: AssetIntelligenceTools (MCP) + REST /api/v13/* routes."""

import json
import os
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer

from asset_intelligence.service import AssetIntelligenceService
from data.rest_api import make_handler
from data.service import MarketDataService
from data_generation.generator import generate_asset_dataset
from event_intelligence.backtest import run_event_backtest
from event_intelligence.event_memory.store import EventStore
from mcp_server.asset_tools import AssetIntelligenceTools


class TestAssetBackend(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        self.db = os.path.join(root, "market.db")
        self.synthetic_root = os.path.join(root, "synthetic")
        self.profiles_root = os.path.join(root, "profiles")
        candles_by_asset = {}
        for aid in ("SYNTH_NVDA", "SYNTH_SENSEX"):
            res = generate_asset_dataset(aid, n_sessions=35, root=self.synthetic_root)
            candles_by_asset[aid] = res["candles"]
        self.service = AssetIntelligenceService(
            db_path=self.db, profiles_root=self.profiles_root, synthetic_root=self.synthetic_root)
        store = EventStore(self.db)
        run_event_backtest("SYNTH_NVDA", candles_by_asset["SYNTH_NVDA"], store, clear_existing=True)
        self.tools = AssetIntelligenceTools(self.service)

    def tearDown(self):
        self.tmp.cleanup()

    def test_list_assets(self):
        out = self.tools.list_supported_assets()
        self.assertEqual(out["count"], 5)
        self.assertEqual(out["data_origin"], "synthetic")
        nvda = [a for a in out["assets"] if a["asset_id"] == "SYNTH_NVDA"][0]
        self.assertTrue(nvda["dataset_exists"])

    def test_profile_statistics_patterns_research(self):
        profile = self.tools.get_asset_profile("SYNTH_NVDA")
        self.assertEqual(profile["profile"]["profile_id"], "SYNTH_NVDA")
        self.assertEqual(profile["data_origin"], "synthetic")
        stats = self.tools.get_asset_statistics("SYNTH_NVDA", timeframe="5m")
        self.assertEqual(list(stats["timeframes"].keys()), ["5m"])
        self.assertIn("error", self.tools.get_asset_statistics("SYNTH_NVDA", timeframe="3m"))
        patterns = self.tools.get_asset_patterns("SYNTH_NVDA")
        self.assertGreater(len(patterns["patterns"]), 0)
        research = self.tools.get_asset_research("SYNTH_NVDA")
        self.assertGreater(len(research["experiments"]), 0)

    def test_dataset_info(self):
        info = self.tools.get_synthetic_dataset_info("SYNTH_SENSEX")
        self.assertEqual(info["data_origin"], "synthetic")
        self.assertEqual(info["source"], "simulated")
        self.assertEqual(info["manifest"]["candle_count"], 35 * 78)
        self.assertTrue(info["validation"]["valid"])

    def test_event_tools(self):
        history = self.tools.get_forecast_history(asset_id="SYNTH_NVDA", status="resolved", limit=10)
        self.assertGreater(len(history["events"]), 0)
        first = history["events"][0]
        details = self.tools.get_event_details(first["event_id"])
        self.assertEqual(details["event_id"], first["event_id"])
        self.assertIn("evidence", details)
        evaluation = self.tools.get_event_evaluation(asset_id="SYNTH_NVDA")
        self.assertIn("overall", evaluation)
        active = self.tools.get_active_events(asset_id="SYNTH_NVDA")
        self.assertIn("events", active)

    def test_errors_structured(self):
        self.assertIn("error", self.tools.get_asset_profile("NOPE"))
        self.assertIn("error", self.tools.get_event_details("EVENT_999999"))
        self.assertIn("error", self.tools.get_synthetic_dataset_info("SYNTH_AAPL"))  # not generated in this fixture

    def test_rest_routes(self):
        market = MarketDataService(self.db)
        server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(market, asset_service=self.service))
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            def get(path):
                with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=30) as resp:
                    return json.loads(resp.read().decode())

            assets = get("/api/v13/assets")
            self.assertEqual(assets["count"], 5)
            profile = get("/api/v13/assets/SYNTH_NVDA")
            self.assertEqual(profile["profile"]["profile_id"], "SYNTH_NVDA")
            stats = get("/api/v13/assets/SYNTH_NVDA/statistics")
            self.assertIn("5m", stats["timeframes"])
            events = get("/api/v13/events/history?asset_id=SYNTH_NVDA&status=resolved&limit=5")
            self.assertLessEqual(len(events["events"]), 5)
            evaluation = get("/api/v13/evaluation?asset_id=SYNTH_NVDA")
            self.assertIn("overall", evaluation)
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                get("/api/v13/assets/UNKNOWN_X")
            self.assertEqual(ctx.exception.code, 400)
        finally:
            server.shutdown()

    def test_mcp_server_registers_all_tools(self):
        from mcp_server.server import ASSET_TOOL_NAMES, CROSS_ASSET_TOOL_NAMES, DECISION_TOOL_NAMES, INTELLIGENCE_TOOL_NAMES, RESEARCH_TOOL_NAMES, TOOL_NAMES, build_server

        server, _ = build_server(self.db)
        names = [t.name for t in server._tool_manager.list_tools()]
        expected = sorted(TOOL_NAMES + INTELLIGENCE_TOOL_NAMES + ASSET_TOOL_NAMES + CROSS_ASSET_TOOL_NAMES + RESEARCH_TOOL_NAMES + DECISION_TOOL_NAMES)
        self.assertEqual(sorted(names), expected)
        self.assertEqual(len(names), 57)


if __name__ == "__main__":
    unittest.main()
