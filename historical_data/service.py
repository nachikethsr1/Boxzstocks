"""Historical-data service (V1.8): read models for REST + dashboard.

Storage separation is deliberate: V1.8 ingestion writes to **sidecar**
databases (``<db>.historical.db`` for candles, ``<db>.provenance.db`` for
provenance) derived from the main market DB path. The canonical live store
(used by dashboard charts/MCP/decisions) and its schema are untouched, and
Dataset B/C artefacts are never modified. Stores are created lazily on first
use; read endpoints on a fresh install honestly report "nothing ingested".
"""

from __future__ import annotations

import csv
import tempfile
import threading
from pathlib import Path

from data.store import CandleStore
from historical_data.adapters import AdapterRegistry, default_registry
from historical_data.mapping import (
    DEFAULT_DATASET_B_ROOT,
    DEFAULT_DATASET_C_ROOT,
    InstrumentMappingStore,
    register_dataset_b,
)
from historical_data.pipeline import IngestionEngine, IngestionRequest
from historical_data.provenance import LicensingGate, ProvenanceStore
from historical_data.timestamps import CalendarStore, TimestampEngine


def _count_csv_rows(path: Path) -> int:
    if not path.is_file():
        return 0
    with open(path, newline="", encoding="utf-8") as fh:
        return sum(1 for _ in csv.DictReader(fh))


class HistoricalDataService:
    def __init__(
        self,
        db_path: str,
        dataset_c_root: str | Path = DEFAULT_DATASET_C_ROOT,
        dataset_b_root: str | Path = DEFAULT_DATASET_B_ROOT,
    ) -> None:
        self.db_path = db_path
        self.dataset_c_root = Path(dataset_c_root)
        self.dataset_b_root = Path(dataset_b_root)
        if db_path in ("", ":memory:"):
            # CandleStore cannot use :memory: across connections; isolate in tmp.
            tmp = Path(tempfile.mkdtemp(prefix="stockmind_v18_"))
            base = tmp / "historical"
            self._hist_db = str(base) + ".db"
            self._prov_db = str(base) + ".provenance.db"
        else:
            stem = str(Path(db_path).with_suffix(""))
            self._hist_db = stem + ".historical.db"
            self._prov_db = stem + ".provenance.db"
        self._lock = threading.Lock()
        self._ready = False
        self._store: CandleStore | None = None
        self._provenance: ProvenanceStore | None = None
        self._mapping: InstrumentMappingStore | None = None
        self._timestamps: TimestampEngine | None = None
        self._registry: AdapterRegistry | None = None
        self._calendar: CalendarStore | None = None

    # -- lazy wiring ------------------------------------------------------------

    def _ensure(self) -> None:
        if self._ready:
            return
        with self._lock:
            if self._ready:
                return
            self._store = CandleStore(self._hist_db)
            self._provenance = ProvenanceStore(self._prov_db)
            self._mapping = InstrumentMappingStore.load_dataset_c(
                self.dataset_c_root, symbol_registry=self._provenance
            )
            register_dataset_b(self._mapping, self.dataset_b_root)
            self._calendar = CalendarStore.load_dataset_c(self.dataset_c_root)
            self._timestamps = TimestampEngine(self._calendar)
            self._registry = default_registry(self.dataset_b_root)
            self._ready = True

    @property
    def store(self) -> CandleStore:
        self._ensure()
        assert self._store is not None
        return self._store

    @property
    def provenance(self) -> ProvenanceStore:
        self._ensure()
        assert self._provenance is not None
        return self._provenance

    @property
    def mapping(self) -> InstrumentMappingStore:
        self._ensure()
        assert self._mapping is not None
        return self._mapping

    def engine(self) -> IngestionEngine:
        self._ensure()
        assert self._store and self._provenance and self._mapping and self._timestamps and self._registry
        return IngestionEngine(
            self._store, self._provenance, self._registry, self._mapping, self._timestamps
        )

    # -- read models --------------------------------------------------------------

    def overview(self) -> dict:
        self._ensure()
        summary = self.provenance.summary()
        b_present = (self.dataset_b_root / "candles_1d_prepared.csv").is_file()
        b_instruments = len([
            r for r in self.mapping.list_instruments()
            if r.verification_status == "SYNTHETIC_PREPARED"
        ])
        datasets = [
            {
                "id": "A",
                "name": "Dataset A — licensed real market data",
                "classification": "research_package",
                "label": "RESEARCH ONLY — NO DATA",
                "records": 0,
                "data_status": "no_records",
                "note": (
                    "Provider research + licensing package (datasets/dataset_a). "
                    "No market records are held and no provider is configured; "
                    "nothing here may be treated as observed prices."
                ),
                "path": "datasets/dataset_a",
            },
            {
                "id": "B",
                "name": "Dataset B — synthetic scenarios",
                "classification": "synthetic",
                "label": "SYNTHETIC — NOT REAL OBSERVATIONS",
                "records": int(summary["records_by_provider"].get("dataset_b_synthetic", 0)),
                "data_status": "prepared_present" if b_present else "prepared_missing",
                "instruments": b_instruments,
                "note": (
                    "Simulated scenario candles (source=simulated). Ingested "
                    "records = provenance rows written by V1.8 runs into the "
                    "historical sidecar store."
                ),
                "path": "STOCKMIND_DATA_PREPARATION/prepared_dataset_b",
            },
            {
                "id": "C",
                "name": "Dataset C — reference metadata",
                "classification": "metadata",
                "label": "METADATA — NO PRICES",
                "records": len([
                    r for r in self.mapping.list_instruments()
                    if r.verification_status != "SYNTHETIC_PREPARED"
                ]),
                "data_status": "present",
                "instruments": len([
                    r for r in self.mapping.list_instruments()
                    if r.verification_status != "SYNTHETIC_PREPARED"
                ]),
                "calendar_rows": _count_csv_rows(self.dataset_c_root / "trading_calendars.csv"),
                "corporate_events": _count_csv_rows(self.dataset_c_root / "corporate_events.csv"),
                "note": "Instrument registry, calendars and corporate-action metadata. Contains no prices.",
                "path": "STOCKMIND_DATA_PREPARATION/prepared_dataset_c",
            },
        ]
        return {
            "datasets": datasets,
            "providers": len(self._registry.capabilities()) if self._registry else 0,
            "ingestion": summary,
            "training_gate": (
                "Model training requires EXPLICITLY_ALLOWED licensing or a "
                "recorded approval; synthetic Dataset B is allowed."
            ),
            "historical_db": self._hist_db,
            "provenance_db": self._prov_db,
        }

    def providers(self) -> list[dict]:
        self._ensure()
        assert self._registry
        return self._registry.capabilities()

    def coverage(self) -> dict:
        self._ensure()
        assert self._mapping and self._provenance
        dataset_c = []
        for record in self.mapping.list_instruments():
            if record.verification_status == "SYNTHETIC_PREPARED":
                continue
            engine_symbol = self.provenance.get_engine_symbol(record.instrument_id)
            stored: dict = {}
            if engine_symbol:
                for tf in self.store.timeframes_for(engine_symbol):
                    first, last, count = self.store.bounds(engine_symbol, tf)
                    stored[tf] = {"count": count, "first_ts": first, "last_ts": last}
            dataset_c.append({
                "instrument_id": record.instrument_id,
                "symbol": record.symbol,
                "exchange_code": record.exchange_code,
                "asset_type": record.asset_type,
                "verification_status": record.verification_status,
                "engine_symbol": engine_symbol,
                "data_present": bool(stored),
                "store": stored,
                "label": "NO DATA HELD" if not stored else "DATA PRESENT (see provenance)",
            })
        b_symbols = [
            row for row in self.provenance.list_engine_symbols()
            if row["instrument_id"].startswith("SYN:")
        ]
        b_ingested = 0
        b_timeframes: dict[str, int] = {}
        for row in b_symbols:
            for tf in self.store.timeframes_for(row["engine_symbol"]):
                _f, _l, count = self.store.bounds(row["engine_symbol"], tf)
                if count:
                    b_ingested += 1
                    b_timeframes[tf] = b_timeframes.get(tf, 0) + count
        return {
            "dataset_c": dataset_c,
            "dataset_b": {
                "instruments": len([
                    r for r in self.mapping.list_instruments()
                    if r.verification_status == "SYNTHETIC_PREPARED"
                ]),
                "engine_symbols_minted": len(b_symbols),
                "instruments_with_data": b_ingested,
                "bars_by_timeframe": b_timeframes,
                "label": "SYNTHETIC — NOT REAL OBSERVATIONS",
            },
            "datasets_kept_separate": True,
        }

    def quality(self) -> dict:
        self._ensure()
        summary = self.provenance.summary()
        latest_missing = []
        for run in self.provenance.list_runs(limit=5):
            stats = run.get("stats") or {}
            for instrument_id, per in (stats.get("per_instrument") or {}).items():
                latest_missing.append({
                    "run_id": run["run_id"],
                    "instrument_id": instrument_id,
                    "missing_count": per.get("missing_count"),
                    "basis": per.get("missing_basis"),
                })
        return {
            "provenance": summary,
            "quarantine": summary["quarantine"],
            "recent_missing": latest_missing,
            "note": "Missing bars are enumerated only — never fabricated or filled.",
        }

    def runs(self, limit: int = 20) -> list[dict]:
        self._ensure()
        return self.provenance.list_runs(limit=limit)

    def run(self, run_id: str) -> dict | None:
        self._ensure()
        return self.provenance.get_run(run_id)

    def licensing(self) -> dict:
        self._ensure()
        assert self._registry and self._provenance
        return {
            "providers": [
                {
                    "provider_id": c["provider_id"],
                    "licensing_status": c.get("licensing_status", "NOT_DOCUMENTED"),
                    "dataset_classification": c.get("dataset_classification", "unknown"),
                    "status": c.get("status", "unknown"),
                }
                for c in self._registry.capabilities()
            ],
            "approvals_recorded": self.provenance.summary()["licensing_approvals"],
            "recent_decisions": self.provenance.recent_gate_decisions(limit=20),
            "rule": (
                "training requires EXPLICITLY_ALLOWED or a recorded approval; "
                "silence/UNCLEAR never permits training"
            ),
        }

    # -- actions --------------------------------------------------------------------

    def gate_check(self, provider_id: str, purpose: str) -> dict:
        self._ensure()
        assert self._provenance and self._registry
        gate = LicensingGate(self.provenance, self._registry)
        return gate.evaluate(provider_id, purpose).to_dict()

    def ingest_dataset_b(
        self,
        timeframe: str = "1d",
        instrument_id: str | None = None,
        limit: int | None = None,
        purpose: str = "ingest_replay",
    ) -> dict:
        if timeframe not in ("1d", "5m"):
            raise ValueError(f"Dataset B ingestion supports 1d/5m, got {timeframe!r}")
        request = IngestionRequest(
            provider_id="dataset_b_synthetic",
            timeframe=timeframe,
            instrument_id=instrument_id,
            limit=limit,
            purpose=purpose,
        )
        return self.engine().ingest(request).to_dict()
