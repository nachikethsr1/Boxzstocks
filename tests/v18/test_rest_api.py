"""V1.8 REST API tests (handler-level, ephemeral port, tmp stores)."""

import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from data.rest_api import make_server
from data.service import MarketDataService
from historical_data.service import HistoricalDataService


class TestV18RestApi(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        db_path = f"{self._tmp.name}/market.db"
        self.market = MarketDataService(db_path)
        self.historical = HistoricalDataService(db_path=db_path)
        self.server = make_server(
            self.market, "127.0.0.1", 0, historical_service=self.historical
        )
        self.port = self.server.server_address[1]
        self._thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self._thread.start()
        self.addCleanup(self._stop)

    def _stop(self):
        self.server.shutdown()
        self.server.server_close()
        self._thread.join(timeout=5)

    def _get(self, path):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=10) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def _post(self, path, payload):
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def test_overview_labels_datasets_honestly(self):
        overview = self._get("/api/v18/overview")
        by_id = {d["id"]: d for d in overview["datasets"]}
        self.assertIn("NO DATA", by_id["A"]["label"])
        self.assertEqual(by_id["A"]["records"], 0)
        self.assertIn("SYNTHETIC", by_id["B"]["label"])
        self.assertEqual(by_id["B"]["instruments"], 189)
        self.assertEqual(by_id["C"]["label"], "METADATA — NO PRICES")
        self.assertEqual(by_id["C"]["instruments"], 23)

    def test_providers_and_licensing_gate(self):
        providers = {p["provider_id"]: p for p in self._get("/api/v18/providers")["providers"]}
        self.assertEqual(providers["dataset_b_synthetic"]["dataset_classification"], "B")
        self.assertEqual(providers["licensed_provider"]["status"], "not_configured")
        denied = self._post("/api/v18/gate/check",
                            {"provider_id": "licensed_provider", "purpose": "training"})
        self.assertFalse(denied["allowed"])
        allowed = self._post("/api/v18/gate/check",
                             {"provider_id": "dataset_b_synthetic", "purpose": "training"})
        self.assertTrue(allowed["allowed"])

    def test_dataset_b_ingest_then_runs_and_coverage(self):
        report = self._post("/api/v18/ingest/dataset-b", {
            "timeframe": "1d", "instrument_id": "SYN:XSYN:F0001", "limit": 5,
        })
        self.assertEqual(report["status"], "completed")
        self.assertEqual(report["accepted"], 5)
        runs = self._get("/api/v18/ingestion/runs?limit=3")["runs"]
        self.assertTrue(any(r["run_id"] == report["run_id"] for r in runs))
        coverage = self._get("/api/v18/coverage")
        self.assertGreaterEqual(coverage["dataset_b"]["bars_by_timeframe"].get("1d", 0), 5)
        self.assertEqual(len(coverage["dataset_c"]), 23)
        self.assertTrue(all(not c["data_present"] for c in coverage["dataset_c"]))

    def test_unknown_v18_route_is_400(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/v18/bogus")
        self.assertEqual(ctx.exception.code, 400)


if __name__ == "__main__":
    unittest.main()
