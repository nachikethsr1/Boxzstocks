"""V1.9 Stage 1 — raw vs adjusted price validation (exact numbers)."""

import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

from historical_data.adapters import RawRecord
from historical_data.corporate_actions import (
    AdjustmentEngine,
    CorporateActionEvent,
    load_dataset_b_events,
    load_dataset_c_events,
)
from historical_data.pipeline import IngestionRequest
from historical_data.provenance import ProvenanceStore
from historical_data.service import HistoricalDataService
from historical_data.timestamps import CalendarStore, TimestampEngine
from historical_data.validation import NOW_TS, _Stack, _records


def _bars(n=12, close0=800.0):
    out = []
    base = int(datetime(2027, 1, 4, tzinfo=timezone.utc).timestamp())
    for i in range(n):
        c = close0 - 10 * i
        out.append({"ts": base + 86400 * i, "open": c + 1, "high": c + 2,
                    "low": c - 2, "close": c, "volume": 1000.0 + i})
    return out


class TestExactAdjustmentMath(unittest.TestCase):
    def test_split_4for1_exact(self):
        bars = _bars()
        ev = CorporateActionEvent(event_id="S", event_type="STOCK_SPLIT",
                                  effective_ts=bars[6]["ts"], price_factor=0.25,
                                  share_factor=4.0)
        adj, audit = AdjustmentEngine().apply(bars, [ev])
        self.assertEqual(adj[0]["close"], 200.0)   # 800 * 0.25
        self.assertEqual(adj[5]["close"], 187.5)   # 750 * 0.25
        self.assertEqual(adj[6]["close"], bars[6]["close"])  # factor 1 from ex-date
        self.assertEqual(adj[0]["volume"], bars[0]["volume"] * 4.0)
        self.assertEqual(audit[0].factor_after, 1.0)
        self.assertEqual(audit[0].factor_before, 0.25)

    def test_reverse_split_exact(self):
        bars = _bars(close0=12.0)
        ev = CorporateActionEvent(event_id="R", event_type="REVERSE_SPLIT",
                                  effective_ts=bars[4]["ts"], price_factor=10.0,
                                  share_factor=0.1)
        adj, _ = AdjustmentEngine().apply(bars, [ev])
        self.assertEqual(adj[0]["close"], 120.0)
        self.assertAlmostEqual(adj[0]["volume"], bars[0]["volume"] * 0.1)

    def test_dividend_factor_exact(self):
        bars = _bars(close0=200.0)  # closes 200,190,...
        # ex at bar 4; prior close (bar3) = 170; cash 17 -> factor 0.9
        ev = CorporateActionEvent(event_id="D", event_type="DIVIDEND",
                                  effective_ts=bars[4]["ts"], cash_amount=17.0)
        adj, audit = AdjustmentEngine().apply(bars, [ev])
        self.assertAlmostEqual(adj[0]["close"], 180.0, places=9)
        self.assertIn("1-17/170", audit[0].detail)

    def test_dividend_no_prior_close_audited(self):
        bars = _bars()
        ev = CorporateActionEvent(event_id="D0", event_type="DIVIDEND",
                                  effective_ts=bars[0]["ts"], cash_amount=5.0)
        adj, audit = AdjustmentEngine().apply(bars, [ev])
        self.assertEqual(audit[0].method, "dividend_no_prior_close")
        self.assertEqual([a["close"] for a in adj], [b["close"] for b in bars])

    def test_rights_terp_exact(self):
        bars = _bars(close0=110.0)  # bar2 close = 90
        ev = CorporateActionEvent(event_id="RT", event_type="RIGHTS_ISSUE",
                                  effective_ts=bars[3]["ts"], rights_ratio=1.0,
                                  subscription_price=50.0)
        adj, audit = AdjustmentEngine().apply(bars, [ev])
        # TERP = (90 + 1*50)/2 = 70; factor = 70/90
        self.assertAlmostEqual(adj[0]["close"], 110.0 * 70.0 / 90.0, places=9)
        self.assertIn("rights_terp", audit[0].method)

    def test_inputs_never_mutated(self):
        bars = _bars()
        snapshot = [dict(b) for b in bars]
        ev = CorporateActionEvent(event_id="S", event_type="STOCK_SPLIT",
                                  effective_ts=bars[6]["ts"], price_factor=0.25)
        AdjustmentEngine().apply(bars, [ev])
        self.assertEqual(bars, snapshot)

    def test_multiple_splits_cumulative(self):
        bars = _bars()
        evs = [
            CorporateActionEvent(event_id="S1", event_type="STOCK_SPLIT",
                                 effective_ts=bars[4]["ts"], price_factor=0.5),
            CorporateActionEvent(event_id="S2", event_type="STOCK_SPLIT",
                                 effective_ts=bars[8]["ts"], price_factor=0.25),
        ]
        adj, _ = AdjustmentEngine().apply(bars, evs)
        self.assertEqual(adj[0]["close"], bars[0]["close"] * 0.125)
        self.assertEqual(adj[5]["close"], bars[5]["close"] * 0.25)
        self.assertEqual(adj[9]["close"], bars[9]["close"])

    def test_event_order_irrelevant(self):
        bars = _bars()
        evs = [
            CorporateActionEvent(event_id="S1", event_type="STOCK_SPLIT",
                                 effective_ts=bars[4]["ts"], price_factor=0.5),
            CorporateActionEvent(event_id="D1", event_type="DIVIDEND",
                                 effective_ts=bars[7]["ts"], cash_amount=10.0),
        ]
        a1, _ = AdjustmentEngine().apply(bars, evs)
        a2, _ = AdjustmentEngine().apply(bars, list(reversed(evs)))
        self.assertEqual([r["close"] for r in a1], [r["close"] for r in a2])


class TestStoredSeparation(unittest.TestCase):
    def test_adjusted_series_separate_and_idempotent(self):
        with tempfile.TemporaryDirectory() as td:
            stack = _Stack(Path(td))
            stack.register("prov_a", "ACME", "XTST")
            bars = _bars()
            stack.add_provider("prov_a", _records("prov_a", "ACME", "XTST", "1d", bars))
            stack.ingest("prov_a", "1d")
            sym = stack.mapping.engine_symbol("EQ:XTST:ACME")
            ev = CorporateActionEvent(event_id="SPL", event_type="STOCK_SPLIT",
                                      instrument_id="EQ:XTST:ACME",
                                      effective_ts=bars[6]["ts"], price_factor=0.25)
            r1 = stack.engine.build_adjusted_series("EQ:XTST:ACME", "1d", [ev, ev])
            raw_rows = stack.stored(sym, "1d")
            r2 = stack.engine.build_adjusted_series("EQ:XTST:ACME", "1d", [ev])
            self.assertEqual([b["close"] for b in raw_rows], [b["close"] for b in bars])
            self.assertEqual(r1["adjusted_bars"], 12)
            self.assertEqual(r2["audit_entries_new"], 0)  # idempotent audit
            adjusted = stack.provenance.query_adjusted(sym, "1d")
            self.assertEqual(adjusted[0]["close"], 200.0)
            self.assertEqual(adjusted[0]["cumulative_factor"], 0.25)
            self.assertEqual(adjusted[11]["cumulative_factor"], 1.0)
            # distinct bases remain distinguishable via provenance
            self.assertEqual(stack.provenance.adjustment_statuses("EQ:XTST:ACME", "1d"),
                             {"unadjusted"})

    def test_dataset_b_event_factor_exact_end_to_end(self):
        # Real Dataset B synthetic loader: find a split event with factor 0.25
        events = load_dataset_b_events()
        target = next(e for e in events if e.price_factor == 0.25 and e.instrument_id)
        self.assertEqual(target.dataset_classification, "B")
        with tempfile.TemporaryDirectory() as td:
            svc = HistoricalDataService(db_path=str(Path(td) / "m.db"))
            rep = svc.ingest_dataset_b(timeframe="1d", instrument_id=target.instrument_id)
            self.assertEqual(rep["status"], "completed")
            self.assertGreater(rep["accepted"], 0)
            built = svc.engine().build_adjusted_series(
                target.instrument_id, "1d", events)
            self.assertGreater(built["audit_entries_new"], 0)
            sym = built["engine_symbol"]
            adjusted = svc.provenance.query_adjusted(sym, "1d")
            raw = svc.store.query_candles(sym, "1d", limit=100000)
            self.assertEqual(len(adjusted), len(raw))
            ex = target.ex_ts()
            for a_row, r_row in zip(adjusted, raw):
                self.assertEqual(a_row["ts"], r_row["ts"])  # raw untouched, aligned
                if a_row["ts"] < ex:
                    self.assertAlmostEqual(
                        a_row["close"], r_row["close"] * a_row["cumulative_factor"], places=9)
                else:
                    self.assertEqual(a_row["cumulative_factor"], 1.0)

    def test_dataset_c_events_carry_announcement(self):
        events = load_dataset_c_events()
        self.assertTrue(events)
        with_ann = [e for e in events if e.announcement_ts is not None]
        self.assertGreater(len(with_ann), 0)
        for e in with_ann:
            self.assertLessEqual(e.announcement_ts, e.ex_ts() or e.announcement_ts)


if __name__ == "__main__":
    unittest.main()
