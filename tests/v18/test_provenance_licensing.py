"""V1.8 provenance-store and licensing-gate tests."""

import tempfile
import unittest

from historical_data.adapters import (
    AdapterCapability,
    AdapterRegistry,
    LicensingStatus,
    MockAdapter,
    default_registry,
)
from historical_data.provenance import LicensingGate, ProvenanceStore, content_hash


def mock_provider(provider_id, status, configured=True):
    cap = AdapterCapability(
        provider_id=provider_id,
        name=f"Mock {provider_id}",
        category="mock",
        status="configured" if configured else "not_configured",
        supported_instruments=["NVDA"],
        supported_exchanges=["XNAS"],
        supported_intervals=["1d"],
        available_date_range="fixture",
        currencies=["USD"],
        adjustment_policy="as supplied",
        update_frequency="static",
        rate_limits="none",
        licensing=f"mock licensing ({status})",
        attribution="n/a",
        candle_source="simulated" if configured else None,
        candle_quality="simulated" if configured else None,
        licensing_status=status,
        dataset_classification="mock",
    )
    return MockAdapter([], capability=cap)


class TestContentHash(unittest.TestCase):
    def test_deterministic_and_sensitive(self):
        a = content_hash("p", "I", "1d", 100, 1, 2, 0.5, 1.5, 10)
        b = content_hash("p", "I", "1d", 100, 1, 2, 0.5, 1.5, 10)
        c = content_hash("p", "I", "1d", 100, 1, 2, 0.5, 1.5, 11)
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)


class TestProvenanceStore(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.prov = ProvenanceStore(f"{self._tmp.name}/prov.db")

    def test_engine_symbol_registry_uniqueness(self):
        self.prov.put_engine_symbol("EQ:XNAS:NVDA", "XNAS_NVDA", "NVDA", "XNAS")
        self.assertEqual(self.prov.get_engine_symbol("EQ:XNAS:NVDA"), "XNAS_NVDA")
        self.assertEqual(self.prov.engine_symbol_owner("XNAS_NVDA"), "EQ:XNAS:NVDA")
        with self.assertRaises(ValueError):
            self.prov.put_engine_symbol("EQ:XNAS:AMD", "XNAS_NVDA", "AMD", "XNAS")
        with self.assertRaises(ValueError):
            self.prov.put_engine_symbol("EQ:XNAS:NVDA", "OTHER", "NVDA", "XNAS")

    def test_quarantine_summary(self):
        self.prov.add_quarantine("validation", "VALIDATION", {"x": 1})
        self.prov.add_quarantine("conflict", "CONFLICT_WITH_STORED", {"x": 2})
        summary = self.prov.quarantine_summary()
        self.assertEqual(summary["total"], 2)
        self.assertEqual(summary["by_reason"]["VALIDATION"], 1)

    def test_run_lifecycle_and_resume_lookup(self):
        run_id = self.prov.start_run("p", "EQ:XNAS:NVDA", "1d", "ingest_replay", {"a": 1})
        self.prov.update_run(run_id, cursor={"instruments": {"EQ:XNAS:NVDA": 123}})
        found = self.prov.latest_incomplete_run("p", "EQ:XNAS:NVDA", "1d")
        self.assertIsNotNone(found)
        self.assertEqual(found["run_id"], run_id)
        self.assertEqual(found["cursor"]["instruments"]["EQ:XNAS:NVDA"], 123)
        self.prov.update_run(run_id, status="completed", finished=True)
        self.assertIsNone(self.prov.latest_incomplete_run("p", "EQ:XNAS:NVDA", "1d"))
        self.assertEqual(self.prov.get_run(run_id)["status"], "completed")
        self.assertEqual(len(self.prov.list_runs()), 1)


class TestLicensingGate(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.prov = ProvenanceStore(f"{self._tmp.name}/prov.db")
        self.registry = AdapterRegistry()
        self.registry.register(mock_provider("allowed_mock", LicensingStatus.EXPLICITLY_ALLOWED))
        self.registry.register(mock_provider("unclear_mock", LicensingStatus.UNCLEAR))
        self.registry.register(mock_provider("prohibited_mock", LicensingStatus.EXPLICITLY_PROHIBITED))
        self.registry.register(mock_provider("needs_permission", LicensingStatus.REQUIRES_WRITTEN_PERMISSION))
        self.gate = LicensingGate(self.prov, self.registry)

    def test_allowed_provider_passes_all_gates(self):
        self.assertTrue(self.gate.evaluate("allowed_mock", "training").allowed)
        self.assertTrue(self.gate.evaluate("allowed_mock", "ingest_replay").allowed)

    def test_unclear_never_trains_but_may_ingest_for_replay(self):
        training = self.gate.evaluate("unclear_mock", "training")
        self.assertFalse(training.allowed)
        ingest = self.gate.evaluate("unclear_mock", "ingest_replay")
        self.assertTrue(ingest.allowed)
        self.assertIn("unverified", ingest.reason.lower())

    def test_prohibited_denied_everywhere(self):
        self.assertFalse(self.gate.evaluate("prohibited_mock", "training").allowed)
        self.assertFalse(self.gate.evaluate("prohibited_mock", "ingest_replay").allowed)

    def test_requires_written_permission_denies_training(self):
        self.assertFalse(self.gate.evaluate("needs_permission", "training").allowed)

    def test_not_configured_licensed_provider_denied(self):
        gate = LicensingGate(self.prov, default_registry())
        decision = gate.evaluate("licensed_provider", "training")
        self.assertFalse(decision.allowed)
        self.assertIn("not configured", decision.reason)
        self.assertFalse(gate.evaluate("licensed_provider", "ingest_replay").allowed)

    def test_dataset_b_synthetic_may_train(self):
        gate = LicensingGate(self.prov, default_registry())
        self.assertTrue(gate.evaluate("dataset_b_synthetic", "training").allowed)

    def test_recorded_approval_opens_training_gate(self):
        self.assertFalse(self.gate.evaluate("unclear_mock", "training").allowed)
        self.prov.record_approval("unclear_mock", "training", approved_by="tester", note="unit test")
        self.assertTrue(self.gate.evaluate("unclear_mock", "training").allowed)
        decisions = self.prov.recent_gate_decisions(limit=10)
        self.assertGreaterEqual(len(decisions), 2)  # every decision persisted

    def test_unknown_purpose_rejected(self):
        with self.assertRaises(ValueError):
            self.gate.evaluate("allowed_mock", "teleport")


if __name__ == "__main__":
    unittest.main()
