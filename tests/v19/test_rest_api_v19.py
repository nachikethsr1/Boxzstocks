"""V1.9 REST API tests (/api/v19/*): overview, latest, run + persistence.

The suite runner is monkeypatched to a canned payload for the REST-shape
and persistence assertions (the real 31-scenario suite is executed in
test_validation_suite.py); one test exercises ValidationService directly
against a real provenance store.
"""

import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

import historical_data.validation as validation_mod
from data.rest_api import make_server
from data.service import MarketDataService
from historical_data.service import HistoricalDataService
from historical_data.validation import ValidationService

CANNED = {
    "classification": "synthetic_validation",
    "label": "SYNTHETIC VALIDATION — NOT REAL-MARKET PERFORMANCE",
    "started_at": 1800403200,
    "duration_s": 0.01,
    "summary": {"total": 2, "passed": 2, "failed": 0,
                "by_category": {"leakage_audit": {"total": 2, "passed": 2, "failed": 0}}},
    "scenarios": [
        {"id": "S6.1", "category": "leakage_audit", "title": "canned",
         "status": "passed", "expected": "x", "actual": "y", "evidence": {"k": 1},
         "duration_s": 0.001, "classification": "synthetic_validation"},
    ],
}


class TestV19RestApi(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        db_path = f"{self._tmp.name}/market.db"
        self.market = MarketDataService(db_path)
        self.historical = HistoricalDataService(db_path=db_path)
        self.validation = ValidationService(self.historical)
        self.server = make_server(
            self.market, "127.0.0.1", 0,
            historical_service=self.historical,
            validation_service=self.validation,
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
            headers={ "Content-Type": "application/json" },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def test_overview_catalogue_and_never_run_latest(self):
        overview = self._get("/api/v19/overview")
        self.assertEqual(overview["classification"], "synthetic_validation")
        self.assertEqual(overview["scenario_count"], 31)
        self.assertEqual(len(overview["scenario_catalog"]), 31)
        self.assertIsNone(overview["latest_run"])
        latest = self._get("/api/v19/validation/latest")
        self.assertEqual(latest["status"], "never_run")

    def test_post_run_persists_and_latest_returns_it(self):
        with mock.patch.object(validation_mod, "run_validation_suite",
                               return_value=CANNED):
            payload = self._post("/api/v19/validation/run", {})
        self.assertEqual(payload["classification"], "synthetic_validation")
        self.assertTrue(payload["run_id"].startswith("VAL_"))
        self.assertEqual(payload["summary"]["passed"], 2)
        latest = self._get("/api/v19/validation/latest")
        self.assertEqual(latest["run_id"], payload["run_id"])
        self.assertEqual(latest["summary"]["total"], 2)
        self.assertEqual(latest["results"]["scenarios"][0]["id"], "S6.1")
        overview = self._get("/api/v19/overview")
        self.assertEqual(overview["latest_run_id"], payload["run_id"])

    def test_unknown_route_rejected(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/v19/bogus")
        self.assertEqual(ctx.exception.code, 400)

    def test_validation_service_direct_persistence(self):
        with tempfile.TemporaryDirectory() as td:
            svc = HistoricalDataService(db_path=str(Path(td) / "m.db"))
            vs = ValidationService(svc)
            self.assertIsNone(vs.latest())
            with mock.patch.object(validation_mod, "run_validation_suite",
                                   return_value=CANNED):
                out = vs.run_suite()
            self.assertTrue(out["run_id"].startswith("VAL_"))
            latest = vs.latest()
            self.assertEqual(latest["run_id"], out["run_id"])
            self.assertEqual(latest["summary"]["passed"], 2)
            # persisted in the provenance sidecar DB (survives service recreation)
            vs2 = ValidationService(HistoricalDataService(db_path=str(Path(td) / "m.db")))
            self.assertEqual(vs2.latest()["run_id"], out["run_id"])


if __name__ == "__main__":
    unittest.main()
