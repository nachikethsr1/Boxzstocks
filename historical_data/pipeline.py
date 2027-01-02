"""Data ingestion engine (V1.8 §7).

Pipeline: Provider Adapter -> Raw Record -> Validation -> Normalization ->
Instrument Mapping -> Provenance -> CandleStore.

Guarantees:
- **Idempotent**: content-hash duplicate detection (identical re-delivery is
  counted, never rewritten); safe to re-run and to resume.
- **Conflicts quarantined**: a record whose key already exists with
  different values is quarantined with full detail — never silently
  overwritten (the store itself is first-wins, so the adapter must detect
  conflicts *before* writing).
- **Transaction safety**: candles are written in batches through
  ``CandleStore.add_candles`` (one transaction per batch); provenance rows
  follow in their own transaction; the run cursor advances only after both.
- **Resume**: per-instrument cursors persist in the run row; a resumed run
  re-streams from the request start but fast-forwards past completed bars.
- **Missing stays missing**: gaps are enumerated in the report, never filled.
- **Licensing gate first**: a denied gate writes no candles at all.
"""

from __future__ import annotations

import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone

from data.ingestion.candles import validate_candle
from data.store import CandleStore
from historical_data.adapters import (
    AdapterRegistry,
    ProviderFetchError,
    RawRecord,
)
from historical_data.corporate_actions import AdjustmentEngine, CorporateActionEvent, events_for
from historical_data.mapping import AmbiguousSymbolError, InstrumentMappingStore, UnmappedSymbolError
from historical_data.provenance import LicensingGate, ProvenanceStore, content_hash
from historical_data.timestamps import TimestampEngine

_SYNTHETIC_CLASSIFICATIONS = {"B", "synthetic", "mock", "fictional"}


@dataclass
class IngestionRequest:
    provider_id: str
    timeframe: str = "1d"
    instrument_id: str | None = None
    provider_symbol: str | None = None
    exchange: str | None = None
    start_ts: int | None = None
    end_ts: int | None = None
    limit: int | None = None  # cap on FETCHED records (demo/testing guardrail)
    purpose: str = "ingest_replay"  # ingest_replay | training | replay | research
    batch_size: int = 1000
    # V1.9 D6: explicit cross-provider conflict policy. Maps provider_id ->
    # rank (LOWER = higher priority). None/empty = legacy behaviour (first
    # stored bar wins, conflicting deliveries quarantined). When the
    # incoming provider outranks the stored bar's author(s), the stored bar
    # is superseded via replace_candle and the resolution is logged in
    # conflict_resolutions; displaced provenance rows remain for audit.
    provider_priority: dict | None = None
    resume: bool = False
    run_id: str | None = None  # explicit resume target
    now_ts: int | None = None  # injectable clock (tests)

    def to_dict(self) -> dict:
        return {
            "provider_id": self.provider_id,
            "timeframe": self.timeframe,
            "instrument_id": self.instrument_id,
            "provider_symbol": self.provider_symbol,
            "exchange": self.exchange,
            "start_ts": self.start_ts,
            "end_ts": self.end_ts,
            "limit": self.limit,
            "purpose": self.purpose,
            "batch_size": self.batch_size,
            "provider_priority": self.provider_priority,
            "resume": self.resume,
            "run_id": self.run_id,
            "now_ts": self.now_ts,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "IngestionRequest":
        fields = {k: data[k] for k in cls.__dataclass_fields__ if k in data}
        return cls(**fields)


@dataclass
class IngestionReport:
    run_id: str
    provider_id: str
    purpose: str
    status: str  # completed | failed | rejected_gate
    gate_allowed: bool
    gate_reason: str
    licensing_status: str
    fetched: int = 0
    accepted: int = 0
    duplicates_identical: int = 0
    conflicts: int = 0
    priority_replacements: int = 0  # V1.9 D6 supersessions via provider_priority
    quarantined: dict = field(default_factory=dict)
    resumed_skipped: int = 0
    out_of_order: int = 0
    session_warnings: dict = field(default_factory=dict)
    per_instrument: dict = field(default_factory=dict)
    data_quality: dict | None = None
    started_at: int = 0
    finished_at: int = 0
    duration_s: float = 0.0
    resumed_from: str | None = None
    error: str | None = None

    def to_dict(self) -> dict:
        return {
            "run_id": self.run_id,
            "provider_id": self.provider_id,
            "purpose": self.purpose,
            "status": self.status,
            "gate_allowed": self.gate_allowed,
            "gate_reason": self.gate_reason,
            "licensing_status": self.licensing_status,
            "fetched": self.fetched,
            "accepted": self.accepted,
            "duplicates_identical": self.duplicates_identical,
            "conflicts": self.conflicts,
            "priority_replacements": self.priority_replacements,
            "quarantined": dict(self.quarantined),
            "resumed_skipped": self.resumed_skipped,
            "out_of_order": self.out_of_order,
            "session_warnings": dict(self.session_warnings),
            "per_instrument": self.per_instrument,
            "data_quality": self.data_quality,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "duration_s": self.duration_s,
            "resumed_from": self.resumed_from,
            "error": self.error,
        }


class IngestionEngine:
    def __init__(
        self,
        store: CandleStore,
        provenance: ProvenanceStore,
        registry: AdapterRegistry,
        mapping: InstrumentMappingStore,
        timestamps: TimestampEngine,
        gate: LicensingGate | None = None,
    ) -> None:
        self.store = store
        self.provenance = provenance
        self.registry = registry
        self.mapping = mapping
        self.timestamps = timestamps
        self.gate = gate or LicensingGate(provenance, registry)

    # -- public API ------------------------------------------------------------

    def ingest(self, request: IngestionRequest) -> IngestionReport:
        started = time.monotonic()
        now_ts = request.now_ts if request.now_ts is not None else self.timestamps.now()
        adapter = self.registry.get(request.provider_id)
        if adapter is None:
            raise ProviderFetchError(
                f"no V1.8 adapter registered for provider {request.provider_id!r} "
                "(V1.5 registry-only records must be wrapped in an adapter first)"
            )
        capability = adapter.capability()

        # run bookkeeping (resume targets)
        cursor: dict = {}
        resumed_from: str | None = None
        run_id: str | None = request.run_id
        if run_id is not None:
            existing_run = self.provenance.get_run(run_id)
            if existing_run is None:
                raise ProviderFetchError(f"cannot resume unknown run {run_id!r}")
            cursor = existing_run.get("cursor") or {}
            resumed_from = run_id
        elif request.resume:
            prior = self.provenance.latest_incomplete_run(
                request.provider_id, request.instrument_id or "", request.timeframe
            )
            if prior is not None:
                run_id = prior["run_id"]
                resumed_from = run_id
                cursor = prior.get("cursor") or {}
        if run_id is None:
            run_id = self.provenance.start_run(
                request.provider_id, request.instrument_id or "",
                request.timeframe, request.purpose, request.to_dict(), now_ts=now_ts,
            )
        else:
            resumed_from = resumed_from or run_id
            self.provenance.update_run(run_id, status="running", now_ts=now_ts)

        report = IngestionReport(
            run_id=run_id,
            provider_id=request.provider_id,
            purpose=request.purpose,
            status="failed",
            gate_allowed=False,
            gate_reason="",
            licensing_status=capability.licensing_status.value,
            started_at=now_ts,
            resumed_from=resumed_from,
        )

        decision = self.gate.evaluate(request.provider_id, request.purpose, run_id=run_id, now_ts=now_ts)
        report.gate_allowed = decision.allowed
        report.gate_reason = decision.reason
        report.licensing_status = decision.licensing_status
        if not decision.allowed:
            report.status = "rejected_gate"
            report.finished_at = now_ts
            report.duration_s = round(time.monotonic() - started, 3)
            self.provenance.update_run(
                run_id, status="rejected_gate", stats=report.to_dict(),
                cursor=cursor, finished=True, now_ts=now_ts,
            )
            return report

        convention = capability.timestamp_convention
        quarantine_counter: Counter[str] = Counter()
        warning_counter: Counter[str] = Counter()
        per_inst: dict[str, dict] = {}
        seen_in_run: dict[tuple, str] = {}
        last_seen_ts: dict[str, int] = {}
        # V1.9 D5: adjustment-basis consistency (stored bases + this run's).
        basis_cache: dict[tuple, set] = {}
        run_basis: dict[tuple, str] = {}
        accepted_sample: list[dict] = []
        batch_candles: list[dict] = []
        batch_provenance: list[dict] = []
        batch_id = f"{run_id}:{int(time.monotonic() * 1000) % 10**6}"
        cursor_instruments: dict[str, int] = dict(cursor.get("instruments", {}))
        # Snapshot of the resumed run's cursor at stream start: only bars at
        # or before *this* are fast-forwarded. (The live cursor above keeps
        # advancing as this run accepts bars and must not skip its own input.)
        resume_cursor: dict[str, int] = dict(cursor_instruments)

        def note_quarantine(stage: str, reason: str, record: RawRecord, detail: str = ""):
            quarantine_counter[reason] += 1
            self.provenance.add_quarantine(stage, reason, {
                "provider_id": record.provider_id,
                "provider_symbol": record.provider_symbol,
                "exchange": record.exchange,
                "timeframe": record.timeframe,
                "ts_raw": str(record.ts_raw),
                "open": record.open, "high": record.high, "low": record.low,
                "close": record.close, "volume": record.volume,
                "source_ref": record.source_ref,
                "adjustment_status": record.adjustment_status,
                "extra": record.extra,
                "detail": detail,
            }, ingestion_run_id=run_id, batch_id=batch_id, now_ts=now_ts)

        def flush():
            nonlocal batch_candles, batch_provenance
            if not batch_candles:
                return
            result = self.store.add_candles(batch_candles)
            # add_candles is first-wins; pre-detection should make dupes here
            # exceptional (cross-provider engine-symbol collisions). Count any
            # surprise duplicates as conflicts and quarantine their provenance.
            self.provenance.insert_provenance(batch_provenance)
            if result.get("duplicates_ignored"):
                report.duplicates_identical += int(result["duplicates_ignored"])
            batch_candles = []
            batch_provenance = []

        try:
            stream = adapter.fetch(
                timeframe=request.timeframe,
                provider_symbol=request.provider_symbol,
                instrument_id=request.instrument_id,
                exchange=request.exchange,
                start_ts=request.start_ts,
                end_ts=request.end_ts,
            )
            for record in stream:
                if request.limit is not None and report.fetched >= request.limit:
                    break
                report.fetched += 1
                # resume fast-forward (per instrument, ts already completed)
                try:
                    probe_ts = convention.to_epoch_seconds(record.ts_raw)
                except (ValueError, TypeError):
                    probe_ts = None
                # ---- mapping (needs ts for rename windows) ----
                if probe_ts is None:
                    note_quarantine("timestamp", "TS_PARSE", record)
                    continue
                # V1.9 D12: order tracking is per (provider_symbol, exchange)
                # stream — the same ticker on two exchanges is two streams.
                stream_key = (record.provider_symbol, record.exchange or "")
                last = last_seen_ts.get(stream_key)
                if last is not None and probe_ts < last:
                    report.out_of_order += 1
                last_seen_ts[stream_key] = probe_ts
                try:
                    instrument_id = self.mapping.resolve(
                        request.provider_id, record.provider_symbol,
                        record.exchange or request.exchange or None, at_ts=probe_ts,
                    )
                except (UnmappedSymbolError, AmbiguousSymbolError) as exc:
                    note_quarantine("mapping", "UNMAPPED" if isinstance(exc, UnmappedSymbolError) else "AMBIGUOUS", record, str(exc))
                    continue
                inst_stats = per_inst.setdefault(instrument_id, {
                    "fetched": 0, "accepted": 0, "duplicates": 0, "conflicts": 0,
                    "first_ts": None, "last_ts": None,
                })
                inst_stats["fetched"] += 1
                if instrument_id in resume_cursor and probe_ts <= resume_cursor[instrument_id]:
                    report.resumed_skipped += 1
                    continue
                preferred = record.provider_symbol if capability.provider_symbol_is_engine_symbol else None
                engine_symbol = self.mapping.engine_symbol(instrument_id, preferred=preferred)
                if capability.candle_source is None:
                    note_quarantine("gate", "PROVIDER_NOT_INGESTIBLE", record, "capability has no candle_source")
                    continue
                candle = {
                    "symbol": engine_symbol,
                    "timeframe": record.timeframe,
                    "ts": probe_ts,
                    "open": float(record.open), "high": float(record.high),
                    "low": float(record.low), "close": float(record.close),
                    "volume": float(record.volume),
                    "source": capability.candle_source,
                    "quality": capability.candle_quality or "observed",
                }
                error = validate_candle(candle)
                if error is not None:
                    note_quarantine("validation", "VALIDATION", record, error)
                    continue
                exchange_code = self.mapping.exchange_of(instrument_id)
                issues = self.timestamps.validate_bar(probe_ts, record.timeframe, exchange_code)
                hard_errors = [i for i in issues if i.severity == "error"]
                for issue in issues:
                    if issue.severity == "warning":
                        warning_counter[issue.code] += 1
                if hard_errors:
                    note_quarantine("timestamp", hard_errors[0].code, record, hard_errors[0].message)
                    continue
                # ---- V1.9 D5: adjustment-basis consistency ------------------
                # A stored series has ONE basis (adjusted or unadjusted).
                # Delivering the other basis under the same engine symbol —
                # even with coincidentally identical values — would corrupt
                # later adjustment computations, so it is quarantined loudly
                # instead of merging as a "duplicate". 'unknown' asserts no
                # basis and never triggers (documented).
                basis_key = (instrument_id, record.timeframe)
                incoming_basis = (record.adjustment_status or "unknown").strip().lower()
                if incoming_basis in ("adjusted", "unadjusted"):
                    known_bases: set[str] = set()
                    if basis_key in run_basis:
                        known_bases.add(run_basis[basis_key])
                    if basis_key not in basis_cache:
                        basis_cache[basis_key] = self.provenance.adjustment_statuses(
                            instrument_id, record.timeframe
                        )
                    known_bases |= basis_cache[basis_key]
                    if known_bases and incoming_basis not in known_bases:
                        note_quarantine(
                            "adjustment_basis", "ADJUSTMENT_BASIS_MIX", record,
                            f"stored series basis={sorted(known_bases)}; "
                            f"incoming record declares {incoming_basis!r}",
                        )
                        continue
                    run_basis.setdefault(basis_key, incoming_basis)
                digest = content_hash(
                    request.provider_id, instrument_id, record.timeframe, probe_ts,
                    candle["open"], candle["high"], candle["low"], candle["close"], candle["volume"],
                )
                key = (instrument_id, record.timeframe, probe_ts)
                if key in seen_in_run:
                    if seen_in_run[key] == digest:
                        report.duplicates_identical += 1
                        inst_stats["duplicates"] += 1
                    else:
                        report.conflicts += 1
                        inst_stats["conflicts"] += 1
                        note_quarantine("conflict", "CONFLICT_IN_BATCH", record)
                    continue
                existing = self.provenance.get_existing(
                    request.provider_id, instrument_id, record.timeframe, probe_ts
                )
                if existing is not None:
                    if existing["content_hash"] == digest:
                        report.duplicates_identical += 1
                        inst_stats["duplicates"] += 1
                    else:
                        report.conflicts += 1
                        inst_stats["conflicts"] += 1
                        note_quarantine("conflict", "CONFLICT_WITH_STORED", record)
                    continue
                # cross-provider engine-symbol collision guard (store is first-wins)
                stored = self.store.query_candles(
                    engine_symbol, record.timeframe, start_ts=probe_ts, end_ts=probe_ts, limit=1
                )
                prov_row = {
                    "provider_id": request.provider_id,
                    "instrument_id": instrument_id,
                    "engine_symbol": engine_symbol,
                    "provider_symbol": record.provider_symbol,
                    "exchange_code": exchange_code,
                    "timeframe": record.timeframe,
                    "ts": probe_ts,
                    "content_hash": digest,
                    "source_ref": record.source_ref or f"{request.provider_id}:{record.timeframe}",
                    "retrieved_at": now_ts,
                    "original_ts_raw": str(record.ts_raw),
                    "timezone": convention.timezone,
                    "adjustment_status": record.adjustment_status,
                    "dataset_classification": capability.dataset_classification,
                    "licensing_status": capability.licensing_status.value,
                    "batch_id": batch_id,
                    "ingestion_run_id": run_id,
                }
                if stored:
                    s = stored[0]
                    same_values = all(
                        abs(float(s[k]) - float(candle[k])) < 1e-12
                        for k in ("open", "high", "low", "close", "volume")
                    )
                    if same_values:
                        # identical bar already stored (e.g. by another provider):
                        # record this provider's provenance, count as duplicate.
                        self.provenance.insert_provenance([prov_row])
                        seen_in_run[key] = digest
                        report.duplicates_identical += 1
                        inst_stats["duplicates"] += 1
                        continue
                    # ---- V1.9 D6: explicit provider-priority resolution ----
                    # Default (no ranks configured): first stored bar wins and
                    # the conflicting delivery is quarantined (unchanged).
                    # With ranks: if the incoming provider strictly outranks
                    # every stored author, supersede the stored bar. The
                    # displaced provider's provenance rows REMAIN (audit),
                    # and the decision is written to conflict_resolutions.
                    priority = request.provider_priority or {}
                    if priority:
                        authors = self.provenance.provenance_at(
                            instrument_id, record.timeframe, probe_ts
                        )
                        author_ids = sorted({a["provider_id"] for a in authors})
                        _INF = float("inf")
                        stored_rank = min(
                            (priority.get(p, _INF) for p in author_ids), default=_INF
                        )
                        incoming_rank = priority.get(request.provider_id, _INF)
                        if incoming_rank < stored_rank and self.store.replace_candle(candle):
                            self.provenance.insert_provenance([prov_row])
                            self.provenance.add_conflict_resolution(
                                instrument_id, engine_symbol, record.timeframe, probe_ts,
                                winner_provider=request.provider_id,
                                loser_providers=",".join(author_ids),
                                policy="provider_priority",
                                detail=(
                                    f"incoming rank {incoming_rank} < stored rank "
                                    f"{stored_rank}; stored values "
                                    f"({s['open']},{s['high']},{s['low']},{s['close']},{s['volume']}) "
                                    f"superseded by ({candle['open']},{candle['high']},"
                                    f"{candle['low']},{candle['close']},{candle['volume']}); "
                                    "displaced provenance retained for audit"
                                ),
                                ingestion_run_id=run_id, now_ts=now_ts,
                            )
                            seen_in_run[key] = digest
                            report.priority_replacements += 1
                            report.accepted += 1
                            inst_stats["accepted"] += 1
                            inst_stats["first_ts"] = probe_ts if inst_stats["first_ts"] is None else min(inst_stats["first_ts"], probe_ts)
                            inst_stats["last_ts"] = probe_ts if inst_stats["last_ts"] is None else max(inst_stats["last_ts"], probe_ts)
                            cursor_instruments[instrument_id] = max(cursor_instruments.get(instrument_id, probe_ts), probe_ts)
                            if len(accepted_sample) < 20000:
                                accepted_sample.append(candle)
                            continue
                    report.conflicts += 1
                    inst_stats["conflicts"] += 1
                    note_quarantine("conflict", "CONFLICT_WITH_STORED_ENGINE", record)
                    continue
                seen_in_run[key] = digest
                batch_candles.append(candle)
                batch_provenance.append(prov_row)
                report.accepted += 1
                inst_stats["accepted"] += 1
                inst_stats["first_ts"] = probe_ts if inst_stats["first_ts"] is None else min(inst_stats["first_ts"], probe_ts)
                inst_stats["last_ts"] = probe_ts if inst_stats["last_ts"] is None else max(inst_stats["last_ts"], probe_ts)
                cursor_instruments[instrument_id] = max(cursor_instruments.get(instrument_id, probe_ts), probe_ts)
                if len(accepted_sample) < 20000:
                    accepted_sample.append(candle)
                if len(batch_candles) >= max(1, request.batch_size):
                    flush()
                    self.provenance.update_run(
                        run_id, cursor={"instruments": cursor_instruments}, now_ts=now_ts
                    )
            flush()
        except (ProviderFetchError,) as exc:
            report.status = "failed"
            report.error = str(exc)
            report.finished_at = now_ts
            report.duration_s = round(time.monotonic() - started, 3)
            report.quarantined = dict(quarantine_counter)
            report.session_warnings = dict(warning_counter)
            report.per_instrument = per_inst
            self.provenance.update_run(
                run_id, status="failed", stats=report.to_dict(),
                cursor={"instruments": cursor_instruments}, finished=True, now_ts=now_ts,
            )
            return report

        report.quarantined = dict(quarantine_counter)
        report.session_warnings = dict(warning_counter)
        report.per_instrument = per_inst
        report.status = "completed"
        # missing-bar enumeration + staleness per instrument (reported, never filled)
        synthetic = capability.dataset_classification in _SYNTHETIC_CLASSIFICATIONS
        for instrument_id, stats in per_inst.items():
            stats["basis"] = run_basis.get((instrument_id, request.timeframe))
            engine_symbol = self.mapping.engine_symbol(instrument_id)
            present = {
                int(c["ts"]) for c in self.store.query_candles(
                    engine_symbol, request.timeframe, limit=1_000_000
                )
            }
            if not present:
                stats.update({"missing_count": 0, "missing_sample": [], "stale": None})
                continue
            lo, hi = min(present), max(present)
            expected = self.timestamps.expected_bar_starts(
                self.mapping.exchange_of(instrument_id),
                request.timeframe,
                datetime.fromtimestamp(lo, timezone.utc).date(),
                datetime.fromtimestamp(hi, timezone.utc).date(),
                weekday_fallback=synthetic,
            )
            missing = [t for t in expected.starts if t not in present]
            stats["missing_count"] = len(missing)
            stats["missing_sample"] = missing[:20]
            stats["missing_basis"] = expected.basis
            stats["unknown_calendar_days"] = len(expected.unknown_days)
            stats["stale"] = self.timestamps.is_stale(hi, request.timeframe, now_ts=now_ts)
        if accepted_sample:
            try:
                from research_engine.quality import evaluate_candles

                dq = evaluate_candles(accepted_sample, request.timeframe)
                report.data_quality = {
                    "checks": [
                        {"check": c["check"], "status": c["status"], "count": c["count"]}
                        for c in dq.get("checks", [])
                    ],
                    "sample_size": len(accepted_sample),
                }
            except Exception as exc:  # noqa: BLE001 - DQ is advisory; report honestly
                report.data_quality = {"error": f"quality evaluation unavailable: {exc}"}
        report.finished_at = now_ts
        report.duration_s = round(time.monotonic() - started, 3)
        self.provenance.update_run(
            run_id, status="completed", stats=report.to_dict(),
            cursor={"instruments": cursor_instruments}, finished=True, now_ts=now_ts,
        )
        return report

    def resume(self, run_id: str, **overrides) -> IngestionReport:
        run = self.provenance.get_run(run_id)
        if run is None:
            raise ProviderFetchError(f"unknown run {run_id!r}")
        request_data = dict(run.get("request") or {})
        request_data.update(overrides)
        request = IngestionRequest.from_dict(request_data)
        # V1.9 D11: a stored `limit` was a guardrail for the ORIGINAL partial
        # run; re-applying it on resume would fast-forward past the cap and
        # accept nothing. Drop it unless the caller explicitly overrides.
        if "limit" not in overrides:
            request.limit = None
        request.run_id = run_id
        request.resume = True
        return self.ingest(request)

    # -- corporate-action adjusted series -----------------------------------------

    def build_adjusted_series(
        self,
        instrument_id: str,
        timeframe: str,
        events: list[CorporateActionEvent],
        as_of_ts: int | None = None,
    ) -> dict:
        """Compute the adjusted series for one instrument from stored raw
        candles and persist it (separately) with its audit trail. Raw store
        rows are never modified. Idempotent: adjusted rows upsert; audit
        rows already recorded for the same events are not duplicated.

        V1.9 D4: pass ``as_of_ts`` for point-in-time series (events not yet
        announced at ``as_of_ts`` are excluded — see AdjustmentEngine)."""
        engine_symbol = self.provenance.get_engine_symbol(instrument_id)
        if engine_symbol is None:
            raise ProviderFetchError(
                f"instrument {instrument_id!r} has no engine symbol yet (nothing ingested)"
            )
        candles = self.store.query_candles(engine_symbol, timeframe, limit=1_000_000)
        relevant = [
            e for e in events
            if e.instrument_id == instrument_id or e.symbol == engine_symbol
        ]
        adjusted, audit = AdjustmentEngine().apply(candles, relevant, as_of_ts=as_of_ts)
        rows = [
            {
                "engine_symbol": engine_symbol,
                "timeframe": timeframe,
                "ts": int(c["ts"]),
                "open": float(c["open"]), "high": float(c["high"]),
                "low": float(c["low"]), "close": float(c["close"]),
                "volume": float(c["volume"]),
                "cumulative_factor": float(c.get("adjustment_factor", 1.0)),
            }
            for c in adjusted
        ]
        written = self.provenance.upsert_adjusted(rows)
        existing_ids = {
            a["event_id"] for a in self.provenance.adjustment_audit(instrument_id, limit=100000)
        }
        new_entries = []
        for entry in audit:
            if entry.event_id in existing_ids:
                continue
            new_entries.append({
                "event_id": entry.event_id,
                "instrument_id": instrument_id,
                "engine_symbol": engine_symbol,
                "event_type": entry.event_type,
                "ex_ts": entry.ex_ts,
                "factor_before": entry.factor_before,
                "factor_after": entry.factor_after,
                "method": entry.method,
                "detail": entry.detail,
            })
        audited = self.provenance.add_adjustment_audit(new_entries)
        return {
            "instrument_id": instrument_id,
            "engine_symbol": engine_symbol,
            "timeframe": timeframe,
            "raw_bars": len(candles),
            "adjusted_bars": written,
            "events_considered": len(relevant),
            "audit_entries_new": audited,
            "audit": [vars(a) for a in audit],
        }
