"""V1.9 Stage 7 — end-to-end adversarial scenarios (full pipeline)."""

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from data.replay import ReplaySession
from historical_data.corporate_actions import CorporateActionEvent, events_for, load_dataset_b_events
from historical_data.mapping import SymbolRename
from historical_data.service import HistoricalDataService
from historical_data.validation import _Stack, _records, _session_bars


class TestDatasetBEndToEnd(unittest.TestCase):
    """Adapter -> Raw -> Validation -> Mapping -> Provenance -> Sidecar ->
    Replay over REAL prepared Dataset B (synthetic) with its own event."""

    def test_b_instrument_with_split_full_chain(self):
        events = load_dataset_b_events()
        target = next(e for e in events if e.event_id == "SCE-SCN-0172")
        self.assertEqual(target.price_factor, 0.25)
        with tempfile.TemporaryDirectory() as td:
            svc = HistoricalDataService(db_path=str(Path(td) / "m.db"))
            rep = svc.ingest_dataset_b(timeframe="1d", instrument_id=target.instrument_id)
            self.assertEqual(rep["status"], "completed")
            self.assertEqual(rep["per_instrument"][target.instrument_id]["accepted"], 120)
            built = svc.engine().build_adjusted_series(target.instrument_id, "1d", events)
            sym = built["engine_symbol"]
            raw = svc.store.query_candles(sym, "1d", limit=100000)
            adjusted = svc.provenance.query_adjusted(sym, "1d")
            self.assertEqual(len(raw), 120)
            self.assertEqual(len(adjusted), 120)
            ex = target.ex_ts()
            for r_row, a_row in zip(raw, adjusted):
                if r_row["ts"] < ex:
                    self.assertEqual(a_row["cumulative_factor"], 0.25)
                    self.assertAlmostEqual(a_row["close"], r_row["close"] * 0.25, places=9)
                else:
                    self.assertEqual(a_row["cumulative_factor"], 1.0)
            # replay over adjusted output is chronological & deterministic
            s1 = ReplaySession(adjusted, sym, "1d")
            while not s1.finished:
                s1.step(13)
            s2 = ReplaySession(adjusted, sym, "1d")
            while not s2.finished:
                s2.step(120)
            self.assertEqual(s1.emission_hash, s2.emission_hash)
            # every stored raw bar's provenance says synthetic/B/unadjusted
            prov = svc.provenance.provenance_for(target.instrument_id, "1d", limit=5)
            self.assertTrue(prov)
            for row in prov:
                self.assertEqual(row["dataset_classification"], "B")
                self.assertEqual(row["adjustment_status"], "unadjusted")
                self.assertEqual(row["provider_id"], "dataset_b_synthetic")


class TestCombinedAdversarial(unittest.TestCase):
    def test_split_gap_stale_correction_duplicate(self):
        """Split + missing bar + duplicate + late correction in one chain."""
        with tempfile.TemporaryDirectory() as td:
            stack = _Stack(Path(td))
            stack.register("prov_a", "ACME", "XTST")
            bars = _session_bars(date(2027, 1, 4), close0=400.0, drift=-0.4)
            for b in bars[40:]:  # market split print in raw data
                for k in ("open", "high", "low", "close"):
                    b[k] /= 4.0
                b["volume"] *= 4.0
            delivered = [b for i, b in enumerate(bars) if i != 25]
            stack.add_provider("prov_a", _records("prov_a", "ACME", "XTST", "5m", delivered))
            r1 = stack.ingest("prov_a")
            per = r1["per_instrument"]["EQ:XTST:ACME"]
            self.assertEqual(per["missing_count"], 1)
            self.assertEqual(per["missing_sample"], [bars[25]["ts"]])
            # duplicate burst + stale correction attempt
            dup = _records("prov_a", "ACME", "XTST", "5m", delivered[:3])
            corr_bar = dict(delivered[10])
            corr_bar["close"] += 9.0
            corr_bar["high"] += 9.0
            corr = _records("prov_a", "ACME", "XTST", "5m", [corr_bar],
                            source_ref="correction:stale")
            from historical_data.adapters import MockAdapter

            stack.registry.register(
                MockAdapter(dup + corr, capability=stack.registry.get("prov_a").capability()),
                replace=True)
            r2 = stack.ingest("prov_a")
            self.assertEqual(r2["accepted"], 0)
            self.assertEqual(r2["duplicates_identical"], 3)
            self.assertEqual(r2["conflicts"], 1)
            sym = stack.mapping.engine_symbol("EQ:XTST:ACME")
            ev = CorporateActionEvent(event_id="SPL", event_type="STOCK_SPLIT",
                                      instrument_id="EQ:XTST:ACME",
                                      effective_ts=bars[40]["ts"], price_factor=0.25)
            stack.engine.build_adjusted_series("EQ:XTST:ACME", "5m", [ev])
            adjusted = stack.provenance.query_adjusted(sym, "5m")
            self.assertAlmostEqual(adjusted[0]["close"], bars[0]["close"] / 4.0, places=9)
            # quarantine evidence preserves the correction's original values
            with stack.provenance._connect() as conn:
                row = conn.execute(
                    "SELECT record_json FROM quarantine WHERE reason='CONFLICT_WITH_STORED'"
                ).fetchone()
            rec = json.loads(row[0])
            self.assertEqual(rec["close"], corr_bar["close"])
            self.assertEqual(rec["source_ref"], "correction:stale")

    def test_symbol_change_with_duplicate_delivery(self):
        with tempfile.TemporaryDirectory() as td:
            stack = _Stack(Path(td))
            bars = _session_bars(date(2027, 1, 4))[:12]
            change_ts = bars[6]["ts"]
            stack.mapping.add_rename(SymbolRename("EQ:XTST:ACME", "OLDX", "ACME", change_ts))
            stack.register("prov_a", "OLDX", "XTST")
            stack.register("prov_a", "ACME", "XTST")
            recs = (_records("prov_a", "OLDX", "XTST", "5m", bars[:6])
                    + _records("prov_a", "ACME", "XTST", "5m", bars[6:])
                    + _records("prov_a", "ACME", "XTST", "5m", bars[6:8]))
            stack.add_provider("prov_a", recs)
            rep = stack.ingest("prov_a")
            self.assertEqual(rep["accepted"], 12)
            self.assertEqual(rep["duplicates_identical"], 2)
            # rename window semantics at the mapping layer
            self.assertEqual(
                stack.mapping.resolve("prov_a", "OLDX", "XTST", at_ts=change_ts - 300),
                "EQ:XTST:ACME")
            self.assertEqual(
                stack.mapping.resolve("prov_a", "ACME", "XTST", at_ts=change_ts),
                "EQ:XTST:ACME")
            # documented tolerance: old symbol after the change still
            # identifies the instrument via the rename record (backfill)
            self.assertEqual(
                stack.mapping.resolve("prov_a", "OLDX", "XTST", at_ts=change_ts + 300),
                "EQ:XTST:ACME")
            # but a plain registration with an expired validity window does not
            stack.mapping.register_provider_symbol(
                "prov_a", "EXPX", "XTST", "EQ:XTST:ACME", valid_to_ts=change_ts)
            self.assertEqual(
                stack.mapping.resolve("prov_a", "EXPX", "XTST", at_ts=change_ts - 300),
                "EQ:XTST:ACME")
            with self.assertRaises(Exception):
                stack.mapping.resolve("prov_a", "EXPX", "XTST", at_ts=change_ts + 300)

    def test_unknown_effective_date_action_pipeline_safe(self):
        with tempfile.TemporaryDirectory() as td:
            stack = _Stack(Path(td))
            stack.register("prov_a", "ACME", "XTST")
            bars = _session_bars(date(2027, 1, 4))[:5]
            stack.add_provider("prov_a", _records("prov_a", "ACME", "XTST", "5m", bars))
            stack.ingest("prov_a")
            ev = CorporateActionEvent(event_id="UNDATED", event_type="STOCK_SPLIT",
                                      instrument_id="EQ:XTST:ACME", price_factor=0.5)
            built = stack.engine.build_adjusted_series("EQ:XTST:ACME", "5m", [ev])
            methods = [a["method"] for a in built["audit"]]
            self.assertIn("missing_effective_date", methods)
            sym = built["engine_symbol"]
            adjusted = stack.provenance.query_adjusted(sym, "5m")
            raw = stack.stored(sym)
            self.assertEqual([a["close"] for a in adjusted], [r["close"] for r in raw])


if __name__ == "__main__":
    unittest.main()
