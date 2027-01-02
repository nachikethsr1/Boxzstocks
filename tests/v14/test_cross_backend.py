"""Shared V1.4 backend: service, MCP tools, REST routes, provenance, leakage."""

import json
import os
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer

from cross_asset_intelligence.service import CrossAssetService
from cross_asset_intelligence.store import universe_hash
from data.rest_api import make_handler
from data.service import MarketDataService
from data.store import CandleStore
from data_generation.generator import generate_asset_dataset, read_manifest
from mcp_server.cross_tools import CrossAssetTools


class TestCrossBackend(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        self.db = os.path.join(root, "market.db")
        self.synthetic_root = os.path.join(root, "synthetic")
        self.profiles_root = os.path.join(root, "profiles")
        self.assets = ["SYNTH_NVDA", "SYNTH_AMD", "SYNTH_SENSEX"]
        store = CandleStore(self.db)
        self.hashes = {}
        for aid in self.assets:
            res = generate_asset_dataset(aid, n_sessions=35, root=self.synthetic_root)
            self.hashes[aid] = res["manifest"]["dataset_hash"]
            store.add_candles(res["candles"])
        self.service = CrossAssetService(
            db_path=self.db, synthetic_root=self.synthetic_root, profiles_root=self.profiles_root)
        self.tools = CrossAssetTools(self.service)

    def tearDown(self):
        self.tmp.cleanup()

    def test_correlation_matrix_tool(self):
        out = self.tools.get_correlation_matrix()
        self.assertEqual(out["assets"], sorted(self.assets))
        self.assertEqual(out["data_origin"], "synthetic")
        self.assertEqual(out["dataset_hash"], universe_hash(self.hashes))
        for i in range(3):
            self.assertEqual(out["matrix"][i][i], 1.0)
            self.assertGreater(out["counts"][i][i], 0)
        spear = self.tools.get_correlation_matrix(method="spearman")
        self.assertEqual(spear["method"], "spearman")

    def test_pairwise_and_rolling(self):
        pair = self.tools.get_pairwise_correlation("SYNTH_NVDA", "SYNTH_AMD")
        self.assertIn(pair["status"], ("ok", "insufficient_data"))
        self.assertGreater(pair["count"], 0)
        self.assertIn("error", self.tools.get_pairwise_correlation("SYNTH_NVDA", "NOPE"))
        self.assertIn("error", self.tools.get_pairwise_correlation("SYNTH_NVDA", "SYNTH_NVDA"))
        roll = self.tools.get_rolling_correlation("SYNTH_NVDA", "SYNTH_AMD", window=50)
        self.assertGreater(len(roll["points"]), 0)
        self.assertEqual(roll["window"], 50)

    def test_similarity_and_clusters(self):
        sim = self.tools.get_asset_similarity(asset_id="SYNTH_NVDA")
        self.assertEqual(sim["status"], "ok")
        self.assertEqual(sim["selected_asset"]["asset_id"], "SYNTH_NVDA")
        neigh = self.tools.get_asset_neighbours("SYNTH_NVDA", k=2)
        self.assertEqual(len(neigh["neighbours"]), 2)
        clusters = self.tools.get_asset_clusters(k=2)
        self.assertEqual(clusters["status"], "ok")
        members = sorted(m for c in clusters["clusters"] for m in c["members"])
        self.assertEqual(members, sorted(self.assets))
        details = self.tools.get_cluster_details(clusters["clusters"][0]["cluster_id"], k=2)
        self.assertIn("characteristics", details)
        self.assertIn("error", self.tools.get_cluster_details("C99", k=2))

    def test_market_and_regime(self):
        overview = self.tools.get_market_overview()
        self.assertIn("summary", overview)
        self.assertEqual(overview["summary"]["assets"], sorted(self.assets))
        self.assertTrue(overview["series"]["average_pairwise_correlation"])
        regime = self.tools.get_market_regime()
        self.assertIn(regime["current_regime"], (
            "broad_trending_up", "broad_trending_down", "high_volatility",
            "low_volatility", "mixed_divergent"))
        self.assertIn("evaluation_second_half", regime)

    def test_events_and_experiments(self):
        result = self.service.detect_and_store_events()
        events = self.tools.get_cross_asset_events(limit=10)
        self.assertEqual(events["count"], min(10, result["detected"]))
        if events["events"]:
            details = self.tools.get_cross_asset_event_details(events["events"][0]["event_id"])
            self.assertEqual(details["data_origin"], "synthetic")
        self.assertIn("error", self.tools.get_cross_asset_event_details("XEVENT_NOPE"))
        # idempotent re-detection
        again = self.service.detect_and_store_events()
        self.assertEqual(again["created"], 0)
        exp_result = self.service.run_and_store_experiments()
        self.assertEqual(exp_result["experiments_recorded"], 7)
        exps = self.tools.get_cross_asset_experiment_results(limit=20)
        kinds = {e["kind"] for e in exps["experiments"]}
        self.assertIn("correlation_stability", kinds)
        self.assertIn("cross_feature_predictive_check", kinds)
        for e in exps["experiments"]:
            self.assertTrue(e["dataset_hash"].startswith(universe_hash(self.hashes)[:8]))

    def test_rest_routes(self):
        market = MarketDataService(self.db)
        assets_svc = None
        server = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            make_handler(market, asset_service=assets_svc, cross_service=self.service))
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            def get(path):
                with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=120) as resp:
                    return json.loads(resp.read().decode())

            matrix = get("/api/v14/correlation/matrix?method=pearson")
            self.assertEqual(matrix["assets"], sorted(self.assets))
            overview = get("/api/v14/market/overview")
            self.assertIn("summary", overview)
            clusters = get("/api/v14/clusters?k=2")
            self.assertEqual(clusters["status"], "ok")
            regime = get("/api/v14/market/regime")
            self.assertIn("current_regime", regime)
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                get("/api/v14/correlation/pair?asset_a=SYNTH_NVDA&asset_b=NOPE")
            self.assertEqual(ctx.exception.code, 400)
        finally:
            server.shutdown()

    def test_mcp_registration_57_tools(self):
        from mcp_server.server import (
            ASSET_TOOL_NAMES,
            CROSS_ASSET_TOOL_NAMES,
            INTELLIGENCE_TOOL_NAMES,
            DECISION_TOOL_NAMES,
            RESEARCH_TOOL_NAMES,
            TOOL_NAMES,
            build_server,
        )

        server, _ = build_server(self.db)
        names = [t.name for t in server._tool_manager.list_tools()]
        expected = sorted(TOOL_NAMES + INTELLIGENCE_TOOL_NAMES + ASSET_TOOL_NAMES + CROSS_ASSET_TOOL_NAMES + RESEARCH_TOOL_NAMES + DECISION_TOOL_NAMES)
        self.assertEqual(sorted(names), expected)
        self.assertEqual(len(names), 57)


if __name__ == "__main__":
    unittest.main()
