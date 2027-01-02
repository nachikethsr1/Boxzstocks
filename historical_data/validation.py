"""V1.9 adversarial validation suite for the V1.8 historical-data stack.

Every scenario builds deterministic SYNTHETIC fixtures (Dataset B
classification or mock/test fixtures — never real-market claims), runs the
real pipeline components end-to-end (Adapter -> Raw -> Validation ->
Normalization -> Mapping -> Provenance -> Sidecar Store -> Replay), and
records expected vs actual numerical outcomes. A scenario ``passed`` only
when the actual behaviour matches the documented contract; defects found
by this suite (D1-D10, see reports/v19/BASELINE_V18_AUDIT.md) are covered
as regression scenarios.

The suite is what the dashboard's V1.9 section and `/api/v19/*` execute.
It is also exercised directly by tests/v19. All timestamps are injected
(fixed clock); all randomness is seeded; stores live in temp directories.
Results never assert on wall-clock durations except finiteness — measured
throughputs are reported as evidence, not thresholds.
"""

from __future__ import annotations

import hashlib
import math
import tempfile
import time
from datetime import date, datetime, timezone
from pathlib import Path

from data.ingestion.candles import validate_candle
from data.replay import ReplaySession
from data.store import CandleStore
from historical_data.adapters import (
    AdapterCapability,
    AdapterRegistry,
    LicensingStatus,
    MockAdapter,
    RawRecord,
    TimestampConvention,
)
from historical_data.corporate_actions import AdjustmentEngine, CorporateActionEvent
from historical_data.mapping import InstrumentMappingStore, InstrumentRecord, SymbolRename
from historical_data.pipeline import IngestionEngine, IngestionRequest
from historical_data.provenance import ProvenanceStore
from historical_data.timestamps import CalendarStore, SessionInfo, TimestampEngine

# --------------------------------------------------------------------------
# Deterministic fixture helpers
# --------------------------------------------------------------------------

NOW_TS = int(datetime(2027, 1, 20, tzinfo=timezone.utc).timestamp())
DAY0 = date(2027, 1, 4)  # Monday


def _epoch(day: date, hh: int = 0, mm: int = 0) -> int:
    return int(datetime(day.year, day.month, day.day, hh, mm, tzinfo=timezone.utc).timestamp())


def _session_bars(day: date, *, bars: int = 78, start_min: int = 9 * 60 + 30,
                  step_min: int = 5, close0: float = 100.0, drift: float = 0.01,
                  volume0: float = 1000.0) -> list[dict]:
    """Deterministic 5m bars inside one UTC session (09:30-16:00)."""
    out = []
    open_epoch = _epoch(day) + start_min * 60
    for i in range(bars):
        c = close0 + drift * i
        out.append({
            "ts": open_epoch + i * step_min * 60,
            "open": c - 0.05, "high": c + 0.10, "low": c - 0.10,
            "close": c, "volume": volume0 + 10 * i,
        })
    return out


def _daily_bars(start: int, n: int, close0: float = 400.0, drift: float = -1.0) -> list[dict]:
    out = []
    for i in range(n):
        c = close0 + drift * i
        out.append({
            "ts": start + 86400 * i,
            "open": c + 0.5, "high": c + 1.0, "low": c - 1.0,
            "close": c, "volume": 5000.0 + 100 * i,
        })
    return out


def _records(provider_id: str, symbol: str, exchange: str, timeframe: str,
             bars: list[dict], *, adjustment_status: str = "unadjusted",
             source_ref: str = "fixture", ts_scale: int = 1,
             extra: dict | None = None) -> list[RawRecord]:
    return [
        RawRecord(
            provider_id=provider_id, provider_symbol=symbol, exchange=exchange,
            timeframe=timeframe, ts_raw=int(b["ts"]) * ts_scale,
            open=b["open"], high=b["high"], low=b["low"], close=b["close"],
            volume=b["volume"], source_ref=source_ref,
            adjustment_status=adjustment_status,
            extra=dict(extra or {}),
        )
        for b in bars
    ]


def _calendar() -> CalendarStore:
    """XTST calendar (UTC): Mon/Tue/Fri trading, Wed HOLIDAY, Thu EARLY_CLOSE
    09:30-13:00, Sat/Sun WEEKEND. Other dates absent -> UNKNOWN."""
    def row(day, status, o=None, c=None):
        return SessionInfo("XTST", day, status, o, c, "UTC", "dataset_c_calendar")

    def keyed(day, status, o=None, c=None):
        return (("XTST", day), row(day, status, o, c))

    days = dict([
        keyed(date(2027, 1, 4), "TRADING", "09:30", "16:00"),
        keyed(date(2027, 1, 5), "TRADING", "09:30", "16:00"),
        keyed(date(2027, 1, 6), "HOLIDAY"),
        keyed(date(2027, 1, 7), "EARLY_CLOSE", "09:30", "13:00"),
        keyed(date(2027, 1, 8), "TRADING", "09:30", "16:00"),
        keyed(date(2027, 1, 9), "WEEKEND"),
        keyed(date(2027, 1, 10), "WEEKEND"),
    ])
    return CalendarStore(days, {"XTST": "UTC", "XTS2": "UTC"})


class _Stack:
    """One isolated ingestion stack in a temp directory."""

    def __init__(self, root: Path, *, session_mode: str = "warn",
                 calendar: CalendarStore | None = None) -> None:
        root.mkdir(parents=True, exist_ok=True)
        self.root = root
        self.store = CandleStore(str(root / "hist.db"))
        self.provenance = ProvenanceStore(str(root / "prov.db"))
        self.mapping = InstrumentMappingStore(
            instruments=[
                InstrumentRecord("EQ:XTST:ACME", "ACME", "Acme Test Co", "XTST",
                                 "Test Exchange", "XX", "USD", "EQUITY", "ACTIVE",
                                 "SYNTHETIC_PREPARED"),
                InstrumentRecord("EQ:XTS2:ACME", "ACME", "Acme Test Co (2nd listing)", "XTS2",
                                 "Second Test Exchange", "XX", "USD", "EQUITY", "ACTIVE",
                                 "SYNTHETIC_PREPARED"),
            ],
            symbol_registry=self.provenance,
        )
        self.registry = AdapterRegistry()
        self.timestamps = TimestampEngine(
            calendar or _calendar(), now_ts=NOW_TS, session_mode=session_mode
        )
        self.engine = IngestionEngine(
            self.store, self.provenance, self.registry, self.mapping, self.timestamps
        )

    def add_provider(self, provider_id: str, records: list[RawRecord], *,
                     convention: TimestampConvention | None = None,
                     symbols: list[str] | None = None) -> MockAdapter:
        cap = AdapterCapability(
            provider_id=provider_id,
            name=f"Validation fixture provider {provider_id}",
            category="mock",
            status="configured",
            supported_instruments=symbols or sorted({r.provider_symbol for r in records}),
            supported_exchanges=sorted({r.exchange for r in records if r.exchange}),
            supported_intervals=sorted({r.timeframe for r in records}),
            available_date_range="fixture",
            currencies=["USD"],
            adjustment_policy="as supplied by fixture",
            update_frequency="static fixture",
            rate_limits="none",
            licensing="synthetic test fixture",
            attribution="n/a",
            candle_source="simulated",
            candle_quality="simulated",
            data_format="in-memory RawRecord list",
            timestamp_convention=convention or TimestampConvention(),
            licensing_status=LicensingStatus.EXPLICITLY_ALLOWED,
            dataset_classification="mock",
        )
        adapter = MockAdapter(list(records), capability=cap)
        self.registry.register(adapter)
        return adapter

    def register(self, provider_id: str, symbol: str, exchange: str,
                 instrument_id: str = "EQ:XTST:ACME") -> None:
        self.mapping.register_provider_symbol(provider_id, symbol, exchange, instrument_id)

    def ingest(self, provider_id: str, timeframe: str = "5m", **kw) -> dict:
        kw.setdefault("now_ts", NOW_TS)
        report = self.engine.ingest(IngestionRequest(
            provider_id=provider_id, timeframe=timeframe, **kw))
        return report.to_dict()

    def stored(self, symbol: str, timeframe: str = "5m") -> list[dict]:
        return self.store.query_candles(symbol, timeframe, limit=1_000_000)


def _engine_symbol(stack: _Stack, instrument_id: str = "EQ:XTST:ACME") -> str:
    return stack.mapping.engine_symbol(instrument_id)


def _scenario(sid: str, category: str, title: str, expected: str, fn) -> dict:
    started = time.perf_counter()
    try:
        passed, actual, evidence = fn()
        status = "passed" if passed else "failed"
    except Exception as exc:  # noqa: BLE001 - a crashing scenario is a failed scenario
        import traceback

        status = "failed"
        actual = f"scenario error: {type(exc).__name__}: {exc}"
        evidence = {"error": type(exc).__name__, "detail": str(exc)[:300],
                    "traceback_tail": traceback.format_exc()[-600:]}
    return {
        "id": sid, "category": category, "title": title, "status": status,
        "expected": expected, "actual": actual, "evidence": evidence,
        "duration_s": round(time.perf_counter() - started, 4),
        "classification": "synthetic_validation",
    }


# --------------------------------------------------------------------------
# Stage 1 — raw vs adjusted prices
# --------------------------------------------------------------------------

def _s1_stack_with_split(tmp: Path) -> _Stack:
    stack = _Stack(tmp)
    stack.register("prov_a", "ACME", "XTST")
    bars = _daily_bars(_epoch(date(2027, 1, 4)), 10)  # closes 400,399,...,391
    # price drop at bar 5 simulates the market's own split-day print (raw)
    for b in bars[5:]:
        for k in ("open", "high", "low", "close"):
            b[k] = b[k] / 4.0
        b["volume"] *= 4.0
    stack.add_provider("prov_a", _records("prov_a", "ACME", "XTST", "1d", bars))
    stack.ingest("prov_a", "1d")
    return stack


def _sc_split_preserved() -> tuple[bool, str, dict]:
    with tempfile.TemporaryDirectory(prefix="v19s1_") as td:
        stack = _s1_stack_with_split(Path(td))
        sym = _engine_symbol(stack)
        raw_before = stack.stored(sym, "1d")
        ev = CorporateActionEvent(event_id="SPL1", event_type="STOCK_SPLIT",
                                  instrument_id="EQ:XTST:ACME",
                                  effective_ts=raw_before[5]["ts"], price_factor=0.25)
        result = stack.engine.build_adjusted_series("EQ:XTST:ACME", "1d", [ev])
        raw_after = stack.stored(sym, "1d")
        adjusted = stack.provenance.query_adjusted(sym, "1d")
        adj_first = adjusted[0]["close"] if adjusted else None
        ok = (
            raw_before == raw_after
            and adj_first is not None and abs(adj_first - 100.0) < 1e-9
            and abs(adjusted[5]["close"] - raw_after[5]["close"]) < 1e-9
            and result["raw_bars"] == 10
        )
        return ok, (
            f"raw store unchanged ({len(raw_after)} bars, first close "
            f"{raw_after[0]['close']}); adjusted series separate (first close {adj_first})"
        ), {
            "raw_first_close": raw_before[0]["close"],
            "adjusted_first_close": adj_first,
            "post_split_raw_close": raw_after[5]["close"],
            "post_split_adjusted_close": adjusted[5]["close"] if adjusted else None,
            "raw_store_mutated": raw_before != raw_after,
        }


def _sc_incorrect_adjustment_detected() -> tuple[bool, str, dict]:
    with tempfile.TemporaryDirectory(prefix="v19s1b_") as td:
        stack = _s1_stack_with_split(Path(td))
        bars = _daily_bars(_epoch(date(2027, 1, 4)), 10)
        wrong = [dict(b) for b in bars]
        for b in wrong:  # provider wrongly delivers split-ADJUSTED prices
            for k in ("open", "high", "low", "close"):
                b[k] *= 0.25
        stack.add_provider("prov_b", _records("prov_b", "ACME", "XTST", "1d", wrong,
                                              adjustment_status="adjusted"))
        stack.register("prov_b", "ACME", "XTST")
        rep = stack.ingest("prov_b", "1d")
        quarantine = stack.provenance.quarantine_summary()
        ok = quarantine["by_reason"].get("ADJUSTMENT_BASIS_MIX", 0) == 10 and rep["accepted"] == 0
        return ok, (
            f"adjusted-basis delivery against unadjusted series: accepted="
            f"{rep['accepted']}, ADJUSTMENT_BASIS_MIX quarantined="
            f"{quarantine['by_reason'].get('ADJUSTMENT_BASIS_MIX', 0)}"
        ), {"accepted": rep["accepted"], "quarantine_by_reason": quarantine["by_reason"]}


def _sc_missing_factor_audited() -> tuple[bool, str, dict]:
    bars = _daily_bars(_epoch(date(2027, 1, 4)), 5)
    snapshot = [dict(b) for b in bars]
    ev = CorporateActionEvent(event_id="SPLX", event_type="STOCK_SPLIT",
                              effective_ts=bars[3]["ts"], price_factor=None)
    adjusted, audit = AdjustmentEngine().apply(bars, [ev])
    methods = {a.event_id: a.method for a in audit}
    ok = (methods.get("SPLX") == "split_ratio_missing"
          and all(adj["close"] == raw["close"] for adj, raw in zip(adjusted, bars))
          and bars == snapshot)
    return ok, (
        f"missing factor -> method={methods.get('SPLX')}; adjusted==raw; inputs unmutated={bars == snapshot}"
    ), {"methods": methods}


def _sc_duplicate_application_blocked() -> tuple[bool, str, dict]:
    bars = [{"ts": 1000 * i, "open": 100.0, "high": 101.0, "low": 99.0,
             "close": 100.0, "volume": 1000.0} for i in range(1, 21)]
    ev = CorporateActionEvent(event_id="SPL1", event_type="STOCK_SPLIT",
                              effective_ts=10000, price_factor=0.5)
    once, _ = AdjustmentEngine().apply(bars, [ev])
    twice, audit = AdjustmentEngine().apply(bars, [ev, ev])
    methods = [a.method for a in audit]
    ok = (once[0]["close"] == 50.0 and twice[0]["close"] == 50.0
          and "duplicate_event_skipped" in methods)
    # conflicting redelivery of same id with different factor
    ev_bad = CorporateActionEvent(event_id="SPL1", event_type="STOCK_SPLIT",
                                  effective_ts=10000, price_factor=0.1)
    conflicted, audit2 = AdjustmentEngine().apply(bars, [ev, ev_bad])
    methods2 = [a.method for a in audit2]
    ok = ok and conflicted[0]["close"] == 50.0 and "duplicate_event_conflict_skipped" in methods2
    return ok, (
        f"single={once[0]['close']} duplicated-list={twice[0]['close']} "
        f"conflicting-terms={conflicted[0]['close']} methods={methods}/{methods2}"
    ), {"single_first_close": once[0]["close"], "duplicate_first_close": twice[0]["close"],
        "conflicting_first_close": conflicted[0]["close"], "audit_methods": methods + methods2}


def _sc_mixed_basis_identical_values() -> tuple[bool, str, dict]:
    with tempfile.TemporaryDirectory(prefix="v19s1c_") as td:
        stack = _Stack(Path(td))
        stack.register("prov_a", "ACME", "XTST")
        bars = _daily_bars(_epoch(date(2027, 1, 4)), 5)
        stack.add_provider("prov_a", _records("prov_a", "ACME", "XTST", "1d", bars))
        stack.ingest("prov_a", "1d")
        stack.register("prov_b", "ACME", "XTST")
        stack.add_provider("prov_b", _records(
            "prov_b", "ACME", "XTST", "1d", bars, adjustment_status="adjusted"))
        rep = stack.ingest("prov_b", "1d")
        q = stack.provenance.quarantine_summary()["by_reason"]
        ok = q.get("ADJUSTMENT_BASIS_MIX", 0) == 5 and rep["duplicates_identical"] == 0
        return ok, (
            f"identical values but adjusted basis: duplicates={rep['duplicates_identical']}, "
            f"basis-mix quarantined={q.get('ADJUSTMENT_BASIS_MIX', 0)} (pre-V1.9 counted as duplicates)"
        ), {"duplicates_identical": rep["duplicates_identical"],
            "basis_mix_quarantined": q.get("ADJUSTMENT_BASIS_MIX", 0)}


def _sc_volume_convention() -> tuple[bool, str, dict]:
    bars = _daily_bars(_epoch(date(2027, 1, 4)), 6)
    ex = bars[3]["ts"]
    split = CorporateActionEvent(event_id="SPL", event_type="STOCK_SPLIT",
                                 effective_ts=ex, price_factor=0.25, share_factor=4.0)
    adj, _ = AdjustmentEngine().apply(bars, [split])
    div = CorporateActionEvent(event_id="DIV", event_type="DIVIDEND",
                               effective_ts=ex, cash_amount=4.0)
    adj_div, _ = AdjustmentEngine().apply(bars, [div])
    ok = (adj[0]["volume"] == bars[0]["volume"] * 4.0
          and adj[0]["close"] == bars[0]["close"] * 0.25
          and adj_div[0]["volume"] == bars[0]["volume"]
          and adj[5]["volume"] == bars[5]["volume"])
    return ok, (
        f"split: pre-bar volume x{adj[0]['volume'] / bars[0]['volume']:.1f}, price x0.25; "
        f"dividend: volume x{adj_div[0]['volume'] / bars[0]['volume']:.1f} (unchanged, documented)"
    ), {"split_volume_factor": adj[0]["volume"] / bars[0]["volume"],
        "dividend_volume_factor": adj_div[0]["volume"] / bars[0]["volume"]}


# --------------------------------------------------------------------------
# Stage 2 — corporate actions & replay
# --------------------------------------------------------------------------

def _sc_all_action_types() -> tuple[bool, str, dict]:
    bars = _daily_bars(_epoch(date(2027, 1, 4)), 20, close0=1000.0, drift=0.0)
    events = [
        CorporateActionEvent(event_id="A1", event_type="STOCK_SPLIT",
                             effective_ts=bars[5]["ts"], price_factor=0.5),
        CorporateActionEvent(event_id="A2", event_type="BONUS_ISSUE",
                             effective_ts=bars[8]["ts"], price_factor=2 / 3),
        CorporateActionEvent(event_id="A3", event_type="DIVIDEND",
                             effective_ts=bars[12]["ts"], cash_amount=10.0),
        CorporateActionEvent(event_id="A4", event_type="RIGHTS_ISSUE",
                             effective_ts=bars[15]["ts"], rights_ratio=0.5,
                             subscription_price=500.0),
        CorporateActionEvent(event_id="A5", event_type="SYMBOL_CHANGE",
                             effective_ts=bars[17]["ts"], old_symbol="ACME", new_symbol="ACMX"),
    ]
    adj1, audit1 = AdjustmentEngine().apply(bars, events)
    adj2, _ = AdjustmentEngine().apply(bars, list(events))
    digest = lambda rows: hashlib.sha256(  # noqa: E731
        "\n".join(f"{r['ts']}|{r['close']!r}|{r['volume']!r}" for r in rows).encode()).hexdigest()
    # hand-computed expectation for bar 0: 1000 * 0.5 * (2/3) * (1-10/1000) * TERP
    terp = (1000.0 + 0.5 * 500.0) / 1.5 / 1000.0
    expected0 = 1000.0 * 0.5 * (2 / 3) * (1 - 10.0 / 1000.0) * terp
    methods = sorted(a.method for a in audit1)
    ok = (digest(adj1) == digest(adj2)
          and abs(adj1[0]["close"] - expected0) < 1e-6
          and {"split_bonus_factor", "dividend_adjusted_close", "rights_terp",
               "symbol_change_no_price_adjustment"} <= set(methods)
          and bars[0]["close"] == 1000.0)
    return ok, (
        f"deterministic={digest(adj1) == digest(adj2)}; bar0 adjusted="
        f"{adj1[0]['close']:.6f} expected={expected0:.6f}; methods={methods}"
    ), {"bar0_adjusted_close": adj1[0]["close"], "bar0_expected_close": expected0,
        "audit_methods": methods, "digit_digest_equal": digest(adj1) == digest(adj2)}


def _sc_no_future_action_leakage() -> tuple[bool, str, dict]:
    bars = _daily_bars(_epoch(date(2027, 1, 4)), 20, close0=1000.0, drift=0.0)
    decision_ts = bars[9]["ts"]
    ev = CorporateActionEvent(
        event_id="FUT", event_type="STOCK_SPLIT", effective_ts=bars[15]["ts"],
        announcement_ts=bars[12]["ts"], price_factor=0.5)
    as_of, audit = AdjustmentEngine().apply(bars, [ev], as_of_ts=decision_ts)
    full, _ = AdjustmentEngine().apply(bars, [ev])
    methods = [a.method for a in audit]
    ok = (as_of[0]["close"] == 1000.0 and full[0]["close"] == 500.0
          and "not_announced_as_of" in methods)
    return ok, (
        f"as-of decision_ts bar0 close={as_of[0]['close']} (no leak); full-history="
        f"{full[0]['close']} (distorted by not-yet-announced split); audit={methods}"
    ), {"as_of_bar0_close": as_of[0]["close"], "full_history_bar0_close": full[0]["close"],
        "audit_methods": methods}


def _sc_replay_adjusted_prefix() -> tuple[bool, str, dict]:
    bars = _daily_bars(_epoch(date(2027, 1, 4)), 30)
    ev = CorporateActionEvent(event_id="SPL", event_type="STOCK_SPLIT",
                              effective_ts=bars[20]["ts"], price_factor=0.5)
    adjusted, _ = AdjustmentEngine().apply(bars, [ev])
    rows = [{"symbol": "XTST_ACME", "timeframe": "1d", **b} for b in adjusted]
    s1 = ReplaySession(rows, "XTST_ACME", "1d")
    emitted: list[dict] = []
    while not s1.finished:
        emitted.extend(s1.step(7))
    s2 = ReplaySession(rows, "XTST_ACME", "1d")
    prefix = s2.step(10)
    s3 = ReplaySession(rows, "XTST_ACME", "1d")
    while not s3.finished:
        s3.step(3)
    ts_sorted = all(emitted[i]["ts"] < emitted[i + 1]["ts"] for i in range(len(emitted) - 1))
    ok = (len(emitted) == 30 and ts_sorted
          and [r["ts"] for r in prefix] == [r["ts"] for r in rows[:10]]
          and s1.emission_hash == s3.emission_hash)
    return ok, (
        f"adjusted replay emitted {len(emitted)} bars in ts order={ts_sorted}; "
        f"prefix(10) matches first 10 rows; emission_hash={s1.emission_hash[:12]}..."
    ), {"emitted": len(emitted), "ts_ascending": ts_sorted,
        "emission_hash": s1.emission_hash}


def _sc_unsupported_and_unknown_date() -> tuple[bool, str, dict]:
    bars = _daily_bars(_epoch(date(2027, 1, 4)), 6)
    ev_unknown = CorporateActionEvent(event_id="U1", event_type="SPINOFF",
                                      effective_ts=bars[3]["ts"])
    ev_nodate = CorporateActionEvent(event_id="U2", event_type="STOCK_SPLIT",
                                     price_factor=0.5)
    adjusted, audit = AdjustmentEngine().apply(bars, [ev_unknown, ev_nodate])
    by_id = {a.event_id: a for a in audit}
    ok = (by_id["U1"].method == "no_price_adjustment"
          and "UNSUPPORTED" in by_id["U1"].detail
          and by_id["U2"].method == "missing_effective_date"
          and all(a["close"] == b["close"] for a, b in zip(adjusted, bars)))
    return ok, (
        f"unsupported spinoff audited ({by_id['U1'].method}); dateless split "
        f"audited ({by_id['U2'].method}); prices unchanged"
    ), {"unsupported_method": by_id["U1"].method,
        "unsupported_detail": by_id["U1"].detail[:80],
        "dateless_method": by_id["U2"].method}


# --------------------------------------------------------------------------
# Stage 3 — missing 5-minute candles
# --------------------------------------------------------------------------

def _sc_gap_enumeration() -> tuple[bool, str, dict]:
    with tempfile.TemporaryDirectory(prefix="v19s3_") as td:
        stack = _Stack(Path(td))
        stack.register("prov_a", "ACME", "XTST")
        day = date(2027, 1, 4)
        bars = _session_bars(day)
        delivered = [b for i, b in enumerate(bars) if i not in (10, 20, 21, 22)]
        stack.add_provider("prov_a", _records("prov_a", "ACME", "XTST", "5m", delivered))
        rep = stack.ingest("prov_a")
        per = rep["per_instrument"]["EQ:XTST:ACME"]
        sym = _engine_symbol(stack)
        stored_count = len(stack.stored(sym))
        ok = (rep["accepted"] == len(delivered) == stored_count
              and per["missing_count"] == 4
              and per["missing_basis"] == "dataset_c_calendar")
        return ok, (
            f"accepted={rep['accepted']} stored={stored_count} (nothing fabricated); "
            f"missing_count={per['missing_count']} basis={per['missing_basis']}"
        ), {"accepted": rep["accepted"], "stored": stored_count,
            "missing_count": per["missing_count"], "missing_basis": per["missing_basis"],
            "missing_sample": per["missing_sample"]}


def _sc_missing_first_last() -> tuple[bool, str, dict]:
    with tempfile.TemporaryDirectory(prefix="v19s3b_") as td:
        stack = _Stack(Path(td))
        stack.register("prov_a", "ACME", "XTST")
        bars = _session_bars(date(2027, 1, 4))[2:74]  # drop first 2 and last 4 bars
        stack.add_provider("prov_a", _records("prov_a", "ACME", "XTST", "5m", bars))
        rep = stack.ingest("prov_a")
        per = rep["per_instrument"]["EQ:XTST:ACME"]
        expected_missing = [b["ts"] for b in _session_bars(date(2027, 1, 4))[:2]]
        expected_missing += [b["ts"] for b in _session_bars(date(2027, 1, 4))[74:]]
        ok = per["missing_count"] == 6 and set(per["missing_sample"]) == set(expected_missing)
        return ok, (
            f"missing first/last bars enumerated: count={per['missing_count']} "
            f"sample matches dropped bars={set(per['missing_sample']) == set(expected_missing)}"
        ), {"missing_count": per["missing_count"], "missing_sample": per["missing_sample"],
            "expected_missing": expected_missing}


def _sc_holiday_earlyclose_unknown() -> tuple[bool, str, dict]:
    with tempfile.TemporaryDirectory(prefix="v19s3c_") as td:
        stack = _Stack(Path(td))
        stack.register("prov_a", "ACME", "XTST")
        mon = _session_bars(date(2027, 1, 4))
        tue = _session_bars(date(2027, 1, 5))  # range spans Wed holiday: must not count as missing
        thu = _session_bars(date(2027, 1, 7), bars=42)  # early close 13:00
        stack.add_provider("prov_a", _records("prov_a", "ACME", "XTST", "5m", mon + tue + thu))
        rep = stack.ingest("prov_a")
        per = rep["per_instrument"]["EQ:XTST:ACME"]
        # strict engine: bar after early close must be OUTSIDE_SESSION
        strict = TimestampEngine(_calendar(), now_ts=NOW_TS, session_mode="strict")
        after_close_ts = _epoch(date(2027, 1, 7), 13, 30)
        codes = {(i.code, i.severity) for i in strict.validate_bar(after_close_ts, "5m", "XTST")}
        exp = stack.timestamps.expected_bar_starts(
            "XTST", "5m", date(2027, 1, 6), date(2027, 1, 6))
        exp_unknown_day = stack.timestamps.expected_bar_starts(
            "XTST", "5m", date(2027, 1, 12), date(2027, 1, 12))
        ok = (rep["accepted"] == 78 + 78 + 42 and per["missing_count"] == 0
              and ("OUTSIDE_SESSION", "error") in codes
              and exp.starts == [] and exp.unknown_days == []
              and exp_unknown_day.unknown_days == [date(2027, 1, 12)])
        return ok, (
            f"holiday contributes 0 expected/0 missing; early-close day 42 bars accepted, "
            f"13:30 bar -> OUTSIDE_SESSION error={('OUTSIDE_SESSION', 'error') in codes}; "
            f"unlisted date stays UNKNOWN (unknown_days={[str(d) for d in exp_unknown_day.unknown_days]})"
        ), {"accepted": rep["accepted"], "missing_count": per["missing_count"],
            "early_close_expected_bars": len(thu),
            "holiday_expected": len(exp.starts),
            "unlisted_unknown_days": [str(d) for d in exp_unknown_day.unknown_days]}


def _sc_zero_volume_and_features() -> tuple[bool, str, dict]:
    from research_engine.features import compute_features

    with tempfile.TemporaryDirectory(prefix="v19s3d_") as td:
        stack = _Stack(Path(td))
        stack.register("prov_a", "ACME", "XTST")
        bars = _session_bars(date(2027, 1, 4))
        bars[30]["volume"] = 0.0  # genuine no-trade interval: still an observation
        delivered = [b for i, b in enumerate(bars) if i != 40]
        stack.add_provider("prov_a", _records("prov_a", "ACME", "XTST", "5m", delivered))
        rep = stack.ingest("prov_a")
        sym = _engine_symbol(stack)
        stored = stack.stored(sym)
        zero_stored = any(abs(b["volume"]) < 1e-12 for b in stored)
        feat_rows = [{"symbol": sym, "timeframe": "5m", "source": "simulated",
                      "quality": "simulated", **b} for b in stored]
        default = compute_features(feat_rows, "5m")
        strict = compute_features(feat_rows, "5m", strict_gaps=True)
        gaps = default["gaps"]
        # bar right after the gap: index 40 in delivered series
        strict_after_gap = strict["features"]["log_return"][40]
        default_after_gap = default["features"]["log_return"][40]
        ok = (rep["accepted"] == 77 and zero_stored
              and len(gaps) == 1 and gaps[0]["missing_bars"] == 1
              and strict_after_gap is None and default_after_gap is not None)
        return ok, (
            f"zero-volume bar stored={zero_stored}; gaps metadata={gaps}; "
            f"strict log_return after gap={strict_after_gap} (masked), "
            f"default bridges={default_after_gap is not None} (explicitly reported)"
        ), {"accepted": rep["accepted"], "zero_volume_stored": zero_stored,
            "gaps": gaps, "strict_log_return_after_gap": strict_after_gap,
            "default_log_return_after_gap": default_after_gap}


# --------------------------------------------------------------------------
# Stage 4 — multi-provider conflicts
# --------------------------------------------------------------------------

def _two_provider_stack(tmp: Path) -> _Stack:
    stack = _Stack(tmp)
    stack.register("prov_a", "ACME", "XTST")
    stack.register("prov_b", "ACME", "XTST")
    return stack


def _sc_identical_both_providers() -> tuple[bool, str, dict]:
    with tempfile.TemporaryDirectory(prefix="v19s4_") as td:
        stack = _two_provider_stack(Path(td))
        bars = _session_bars(date(2027, 1, 4))[:10]
        stack.add_provider("prov_a", _records("prov_a", "ACME", "XTST", "5m", bars))
        stack.add_provider("prov_b", _records("prov_b", "ACME", "XTST", "5m", bars))
        ra = stack.ingest("prov_a")
        rb = stack.ingest("prov_b")
        sym = _engine_symbol(stack)
        prov_rows = stack.provenance.provenance_at("EQ:XTST:ACME", "5m", bars[0]["ts"])
        ok = (ra["accepted"] == 10 and rb["accepted"] == 0
              and rb["duplicates_identical"] == 10
              and len(stack.stored(sym)) == 10
              and {r["provider_id"] for r in prov_rows} == {"prov_a", "prov_b"})
        return ok, (
            f"B identical: accepted={rb['accepted']} duplicates={rb['duplicates_identical']}; "
            f"stored bars={len(stack.stored(sym))}; provenance providers="
            f"{sorted(r['provider_id'] for r in prov_rows)} (both preserved)"
        ), {"a_accepted": ra["accepted"], "b_accepted": rb["accepted"],
            "b_duplicates": rb["duplicates_identical"],
            "provenance_providers_first_bar": sorted(r["provider_id"] for r in prov_rows)}


def _sc_conflicting_close_and_priority() -> tuple[bool, str, dict]:
    with tempfile.TemporaryDirectory(prefix="v19s4b_") as td:
        stack = _two_provider_stack(Path(td))
        bars_a = _session_bars(date(2027, 1, 4))[:5]
        bars_b = [dict(b) for b in bars_a]
        for b in bars_b:
            b["close"] += 1.0
            b["high"] += 1.0
        stack.add_provider("prov_a", _records("prov_a", "ACME", "XTST", "5m", bars_a))
        stack.add_provider("prov_b", _records("prov_b", "ACME", "XTST", "5m", bars_b))
        ra = stack.ingest("prov_a")
        sym = _engine_symbol(stack)
        rb_plain = stack.ingest("prov_b")
        q = stack.provenance.quarantine_summary()["by_reason"]
        stored_close_plain = stack.stored(sym)[0]["close"]
        # now with explicit priority: prov_b outranks prov_a -> supersede
        rb_prio = stack.ingest("prov_b", provider_priority={"prov_b": 0, "prov_a": 1})
        # same-provider redelivery of superseded A values is a stored-conflict
        ra_again = stack.ingest("prov_a", provider_priority={"prov_b": 0, "prov_a": 1})
        stored_close_prio = stack.stored(sym)[0]["close"]
        resolutions = stack.provenance.conflict_resolutions(limit=10)
        ok = (ra["accepted"] == 5 and rb_plain["accepted"] == 0
              and q.get("CONFLICT_WITH_STORED_ENGINE", 0) == 5
              and abs(stored_close_plain - bars_a[0]["close"]) < 1e-9
              and rb_prio["priority_replacements"] == 5
              and abs(stored_close_prio - bars_b[0]["close"]) < 1e-9
              and ra_again["priority_replacements"] == 0
              and len(resolutions) == 5
              and all(r["winner_provider"] == "prov_b" for r in resolutions)
              and len(stack.provenance.provenance_at("EQ:XTST:ACME", "5m", bars_a[0]["ts"])) == 2)
        return ok, (
            f"no-priority: B quarantined x{q.get('CONFLICT_WITH_STORED_ENGINE', 0)}, stored kept A; "
            f"priority B>A: replacements={rb_prio['priority_replacements']}, stored now B, "
            f"A-cannot-downgrade replacements={ra_again['priority_replacements']}, "
            f"resolutions logged={len(resolutions)}, displaced provenance retained"
        ), {"plain_b_accepted": rb_plain["accepted"],
            "plain_quarantined": q.get("CONFLICT_WITH_STORED_ENGINE", 0),
            "stored_close_after_plain": stored_close_plain,
            "priority_replacements": rb_prio["priority_replacements"],
            "stored_close_after_priority": stored_close_prio,
            "downgrade_replacements": ra_again["priority_replacements"],
            "resolutions_logged": len(resolutions)}


def _sc_volume_and_timestamp_differences() -> tuple[bool, str, dict]:
    with tempfile.TemporaryDirectory(prefix="v19s4c_") as td:
        stack = _two_provider_stack(Path(td))
        bars_a = _session_bars(date(2027, 1, 4))[:4]
        bars_b_vol = [dict(b) for b in bars_a]
        for b in bars_b_vol:
            b["volume"] += 500.0
        bars_b_late = [dict(bars_a[0])]
        bars_b_late[0]["ts"] += 86400  # next trading day's first bar: a different key entirely
        stack.add_provider("prov_a", _records("prov_a", "ACME", "XTST", "5m", bars_a))
        stack.add_provider("prov_b", _records("prov_b", "ACME", "XTST", "5m", bars_b_vol + bars_b_late))
        ra = stack.ingest("prov_a")
        rb = stack.ingest("prov_b")
        sym = _engine_symbol(stack)
        stored = stack.stored(sym)
        q = stack.provenance.quarantine_summary()["by_reason"]
        ok = (ra["accepted"] == 4 and rb["accepted"] == 1
              and rb["conflicts"] == 4
              and q.get("CONFLICT_WITH_STORED_ENGINE", 0) == 4
              and len(stored) == 5)
        return ok, (
            f"volume-only differences conflict x{rb['conflicts']}; shifted-timestamp bar "
            f"stored as its own key (accepted={rb['accepted']}); total stored={len(stored)}"
        ), {"b_accepted": rb["accepted"], "b_conflicts": rb["conflicts"],
            "stored_total": len(stored)}


def _sc_exchange_separation_and_late_correction() -> tuple[bool, str, dict]:
    with tempfile.TemporaryDirectory(prefix="v19s4d_") as td:
        stack = _Stack(Path(td))
        stack.register("prov_b", "ACME", "XTST", "EQ:XTST:ACME")
        stack.register("prov_b", "ACME", "XTS2", "EQ:XTS2:ACME")
        bars = _session_bars(date(2027, 1, 4))[:3]
        wrong_exchange = _records("prov_b", "ACME", "XBROKEN", "5m", bars)
        right_xtst = _records("prov_b", "ACME", "XTST", "5m", bars)
        right_xts2 = _records("prov_b", "ACME", "XTS2", "5m", bars)
        stack.add_provider("prov_b", wrong_exchange + right_xtst + right_xts2)
        rep = stack.ingest("prov_b")
        q = stack.provenance.quarantine_summary()["by_reason"]
        sym1 = _engine_symbol(stack, "EQ:XTST:ACME")
        sym2 = _engine_symbol(stack, "EQ:XTS2:ACME")
        # late correction: same key, different close, correction source_ref
        stack2_records = [dict(b) for b in bars]
        stack2_records[0]["close"] += 2.0
        stack.add_provider("prov_c", _records("prov_c", "ACME", "XTST", "5m", stack2_records,
                                              source_ref="correction:batch-2"))
        stack.register("prov_c", "ACME", "XTST")
        rep_corr = stack.ingest("prov_c")
        stored_first = stack.stored(sym1)[0]["close"]
        ok = (sym1 != sym2 and rep["accepted"] == 6
              and q.get("UNMAPPED", 0) == 3
              and len(stack.stored(sym1)) == 3 and len(stack.stored(sym2)) == 3
              and rep_corr["accepted"] == 0
              and abs(stored_first - bars[0]["close"]) < 1e-9)
        return ok, (
            f"engine symbols distinct ({sym1} vs {sym2}); wrong-exchange x{q.get('UNMAPPED', 0)} "
            f"UNMAPPED; late correction accepted={rep_corr['accepted']} (quarantined, original kept)"
        ), {"engine_symbol_xtst": sym1, "engine_symbol_xts2": sym2,
            "unmapped_wrong_exchange": q.get("UNMAPPED", 0),
            "correction_accepted": rep_corr["accepted"],
            "stored_first_close": stored_first}


# --------------------------------------------------------------------------
# Stage 5 — late / out-of-order data
# --------------------------------------------------------------------------

def _sc_event_vs_receive() -> tuple[bool, str, dict]:
    with tempfile.TemporaryDirectory(prefix="v19s5_") as td:
        stack = _Stack(Path(td))
        stack.register("prov_a", "ACME", "XTST")
        bars = _session_bars(date(2027, 1, 4))[:3]
        conv = TimestampConvention(epoch_unit="ms", timezone="UTC")
        stack.add_provider("prov_a", _records("prov_a", "ACME", "XTST", "5m", bars, ts_scale=1000),
                           convention=conv)
        rep = stack.ingest("prov_a")
        rows = stack.provenance.provenance_at("EQ:XTST:ACME", "5m", bars[0]["ts"])
        row = rows[0] if rows else {}
        ok = (rep["accepted"] == 3 and row.get("original_ts_raw") == str(bars[0]["ts"] * 1000)
              and row.get("ts") == bars[0]["ts"] and row.get("retrieved_at") == NOW_TS)
        return ok, (
            f"ms-encoded event ts preserved raw={row.get('original_ts_raw')} vs normalized="
            f"{row.get('ts')}; retrieved_at={row.get('retrieved_at')} (injected clock)"
        ), {"original_ts_raw": row.get("original_ts_raw"), "normalized_ts": row.get("ts"),
            "retrieved_at": row.get("retrieved_at")}


def _sc_out_of_order_and_future() -> tuple[bool, str, dict]:
    with tempfile.TemporaryDirectory(prefix="v19s5b_") as td:
        stack = _Stack(Path(td))
        stack.register("prov_a", "ACME", "XTST")
        bars = _session_bars(date(2027, 1, 4))[:20]
        shuffled = bars[::2] + bars[1::2]  # deterministic out-of-order delivery
        future = dict(bars[0])
        future["ts"] = NOW_TS + 86400
        stack.add_provider("prov_a", _records("prov_a", "ACME", "XTST", "5m", shuffled + [future]))
        rep = stack.ingest("prov_a")
        sym = _engine_symbol(stack)
        stored = stack.stored(sym)
        ascending = all(stored[i]["ts"] < stored[i + 1]["ts"] for i in range(len(stored) - 1))
        q = stack.provenance.quarantine_summary()["by_reason"]
        ok = (rep["accepted"] == 20 and rep["out_of_order"] > 0 and ascending
              and q.get("FUTURE_TIMESTAMP", 0) == 1)
        return ok, (
            f"out_of_order counted={rep['out_of_order']}; stored ascending={ascending}; "
            f"future bar quarantined x{q.get('FUTURE_TIMESTAMP', 0)}"
        ), {"accepted": rep["accepted"], "out_of_order": rep["out_of_order"],
            "stored_ascending": ascending, "future_quarantined": q.get("FUTURE_TIMESTAMP", 0)}


def _sc_processor_late_behaviour() -> tuple[bool, str, dict]:
    from decision_engine.observations import ObservationProcessor, make_observation

    p = ObservationProcessor("5m")
    base = _epoch(date(2027, 1, 4), 15, 0)
    o1 = p.classify(make_observation("ACME", "fixture", base, 100.0, receive_ts=base))
    o2 = p.classify(make_observation("ACME", "fixture", base + 300, 101.0, receive_ts=base + 300))
    late_dup = p.classify(make_observation("ACME", "fixture", base + 300, 105.0,
                                           receive_ts=base + 900))
    o3 = p.classify(make_observation("ACME", "fixture", base + 600, 102.0, receive_ts=base + 600))
    fresh = p.freshness("ACME", base + 700)
    stale_lag = p.classify(make_observation("ACME", "fixture", base + 900, 103.0,
                                            receive_ts=base + 900 + 601))
    ok = (o1["classification"] == "new" and o2["classification"] == "new"
          and late_dup["classification"] == "stale" and not late_dup["evaluate"]
          and o3["classification"] == "new"
          and fresh["status"] == "fresh" and fresh["last_price"] == 102.0
          and stale_lag["classification"] == "stale" and not stale_lag["evaluate"])
    return ok, (
        f"conflicting duplicate -> {late_dup['classification']} (not fresh news); next in-order "
        f"-> {o3['classification']} (gap vs monotonic state); freshness last_price="
        f"{fresh['last_price']} status={fresh['status']}; receive-lag -> {stale_lag['classification']}"
    ), {"o1": o1["classification"], "o2": o2["classification"],
        "late_duplicate": late_dup["classification"], "next_in_order": o3["classification"],
        "freshness_last_price": fresh["last_price"], "receive_lag": stale_lag["classification"]}


def _sc_late_bar_decision_prefix() -> tuple[bool, str, dict]:
    from decision_engine.replay import ReplayEngine
    from decision_engine.snapshots import FeatureSnapshotBuilder
    from research_engine.features import compute_features

    bars = _session_bars(date(2027, 1, 4), bars=78)
    # extend deterministically across 3 days of 5m bars for warmup depth
    rows_all: list[dict] = []
    for d_off in range(3):
        day = date(2027, 1, 4 + d_off)
        for b in _session_bars(day, close0=100.0 + d_off, drift=0.05):
            rows_all.append({"symbol": "XTST_ACME", "timeframe": "5m",
                             "source": "simulated", "quality": "simulated", **b})
    inserted_at = 150
    without = rows_all[:inserted_at] + rows_all[inserted_at + 1:]
    # snapshot-level: features at indices < inserted_at identical
    def snapshots(rows):
        payload = compute_features(rows, "5m")
        builder = FeatureSnapshotBuilder(rows, payload, "5m")
        return [builder.build(i) for i in range(len(rows))]

    snaps_with = snapshots(rows_all)
    snaps_without = snapshots(without)
    def _core(snap):
        return {k: v for k, v in snap["values"].items()}

    prefix_equal = all(
        _core(snaps_with[i]) == _core(snaps_without[i]) for i in range(inserted_at)
    )
    eng_with = ReplayEngine(rows_all, "5m").run("XTST_ACME", horizon=12)
    eng_without = ReplayEngine(without, "5m").run("XTST_ACME", horizon=12)
    ids_with = [r["decision_id"] for r in eng_with["records_sample"]]
    ids_without = [r["decision_id"] for r in eng_without["records_sample"]]
    ok = prefix_equal and ids_with == ids_without
    return ok, (
        f"late bar inserted at index {inserted_at}: snapshot values for indices "
        f"<{inserted_at} identical={prefix_equal}; engine first-decision ids unchanged="
        f"{ids_with == ids_without} (n_records with={eng_with['n_records']} without={eng_without['n_records']})"
    ), {"prefix_snapshots_equal": prefix_equal,
        "first_decision_ids_equal": ids_with == ids_without,
        "n_records_with": eng_with["n_records"], "n_records_without": eng_without["n_records"]}


# --------------------------------------------------------------------------
# Stage 6 — ML leakage audit
# --------------------------------------------------------------------------

def _sc_feature_prefix_invariance() -> tuple[bool, str, dict]:
    from research_engine.features import compute_features
    from intelligence.architecture.features import build_features as intel_features
    from data.indicators import compute_indicators

    rows = []
    for i in range(300):
        c = 100.0 + 0.1 * i + (5.0 if i % 37 == 0 else 0.0)
        rows.append({"symbol": "T", "timeframe": "5m", "source": "simulated",
                     "quality": "simulated", "ts": 1700000000 + 300 * i,
                     "open": c - 0.1, "high": c + 0.2, "low": c - 0.2, "close": c,
                     "volume": 1000.0 + i})
    full = compute_features(rows, "5m")
    prefix = compute_features(rows[:120], "5m")
    # mutate the future aggressively: prefix features must not move
    mutated = [dict(r) for r in rows]
    for r in mutated[120:]:
        r["close"] *= 3.0
        r["open"] *= 3.0
        r["high"] *= 3.0
        r["low"] *= 3.0
    full_mut = compute_features(mutated, "5m")
    invariant = all(
        full["features"][name][:120] == full_mut["features"][name][:120] == prefix["features"][name]
        for name in full["features"]
    )
    bars_np = {
        "open": [r["open"] for r in rows], "close": [r["close"] for r in rows],
        "high": [r["high"] for r in rows], "low": [r["low"] for r in rows],
        "volume": [r["volume"] for r in rows],
    }
    import numpy as np

    bars_np = {k: np.array(v) for k, v in bars_np.items()}
    f_full = intel_features(bars_np)
    f_pref = intel_features({k: v[:120] for k, v in bars_np.items()})
    intel_ok = bool(np.array_equal(f_full[:120], f_pref))
    closes = [r["close"] for r in rows]
    ind_full = compute_indicators(closes)
    ind_pref = compute_indicators(closes[:120])
    ind_ok = all(ind_full[k][:120] == ind_pref[k] for k in ind_full)
    ok = invariant and intel_ok and ind_ok
    return ok, (
        f"research features prefix-invariant={invariant}; intelligence features={intel_ok}; "
        f"data.indicators={ind_ok} (future mutation x3 leaves prefix untouched)"
    ), {"research_features_prefix_invariant": invariant,
        "intelligence_features_prefix_invariant": intel_ok,
        "indicators_prefix_invariant": ind_ok}


def _split_overlap(n_windows: int, seq_len: int, max_horizon: int, purge: int) -> tuple[int, int]:
    from intelligence.datasets.sequence_dataset import chronological_window_split

    tr, va, te = chronological_window_split(n_windows, seq_len=seq_len,
                                            max_horizon=max_horizon, purge=purge)
    def label_end(idx):
        return seq_len - 1 + int(idx) + max_horizon
    def input_start(idx):
        return int(idx)  # end - seq_len + 1 == window index
    ov1 = max(0, label_end(tr.max()) - input_start(va.min()) + 1) if len(va) else 0
    ov2 = max(0, label_end(va.max()) - input_start(te.min()) + 1) if len(te) else 0
    return ov1, ov2


def _sc_purge_disjointness() -> tuple[bool, str, dict]:
    from intelligence.datasets.sequence_dataset import chronological_window_split
    from intelligence.evaluation.walk_forward import assert_fold_integrity, make_walk_forward_folds

    old_ov = _split_overlap(5000, 64, 60, purge=60)
    tr, va, te = chronological_window_split(5000, seq_len=64, max_horizon=60)
    new_ov = _split_overlap(5000, 64, 60, purge=64 + 60 - 1)
    default_gap = int(va.min()) - int(tr.max()) if len(va) and len(tr) else -1
    specs = make_walk_forward_folds(20000, n_folds=3)
    wf_ok = True
    for spec in specs:
        assert_fold_integrity(spec)
    wf_purge = specs[0].purge
    ok = (old_ov == (63, 63) and new_ov == (0, 0) and wf_purge == 123 and wf_ok
          and len(tr) > 0 and len(va) > 0 and len(te) > 0)
    return ok, (
        f"OLD purge=60 overlap bars (train->val, val->test)={old_ov}; NEW default purge=123 "
        f"overlap={new_ov}; walk-forward purge={wf_purge}, integrity ok={wf_ok}; "
        f"split sizes train/val/test={len(tr)}/{len(va)}/{len(te)}"
    ), {"old_purge_overlap_bars": list(old_ov), "new_purge_overlap_bars": list(new_ov),
        "walk_forward_purge": wf_purge, "split_sizes": [len(tr), len(va), len(te)]}


def _leakage_fixture(n: int = 2400):
    rows = []
    price = 100.0
    for i in range(n):
        price *= math.exp(0.0002 + 0.01 * math.sin(i / 50.0))
        rows.append({"symbol": "T", "timeframe": "5m", "source": "simulated",
                     "quality": "simulated", "ts": 1700000000 + 300 * i,
                     "open": price * 0.999, "high": price * 1.002, "low": price * 0.998,
                     "close": price, "volume": 1000.0 + (i % 89)})
    return rows


def _sc_compare_models_guards() -> tuple[bool, str, dict]:
    from research_engine.features import FEATURE_CATALOG, compute_features
    from research_engine.ml_research import compare_models

    rows = _leakage_fixture()
    payload = compute_features(rows, "5m")
    # smuggle label-like columns into the payload (the D8 attack)
    payload["features"]["future_close"] = [r["close"] for r in rows]
    payload["features"]["y_regime"] = [1] * len(rows)
    payload["features"]["dataset_id"] = [0] * len(rows)
    res = compare_models(rows, payload, horizon=12)
    names = res.get("feature_names", [])
    smuggled = [nm for nm in ("future_close", "y_regime", "dataset_id") if nm in names]
    catalog_ok = all(FEATURE_CATALOG.get(nm) is not None for nm in names)
    excluded_ok = not ({"log_return", "simple_return"} & set(names))
    max_lb = max((FEATURE_CATALOG[nm]["lookback"] for nm in names
                  if isinstance(FEATURE_CATALOG[nm]["lookback"], int)), default=0)
    purge_ok = res.get("purge_rows") == 12 + max_lb and res.get("max_lookback_bars") == max_lb
    ok = (res.get("status") == "ok" and not smuggled and catalog_ok and excluded_ok and purge_ok)
    return ok, (
        f"smuggled label columns adopted as features={smuggled} (want []); all features in "
        f"causal catalog={catalog_ok}; targets excluded={excluded_ok}; "
        f"purge_rows={res.get('purge_rows')} == horizon+max_lookback={12 + max_lb}"
    ), {"smuggled_features_adopted": smuggled, "feature_names": names,
        "purge_rows": res.get("purge_rows"), "max_lookback_bars": max_lb,
        "split_counts": res.get("split_counts")}


def _sc_scaler_train_only() -> tuple[bool, str, dict]:
    import numpy as np

    from research_engine.ml_research import _fit_logistic

    rng = np.random.default_rng(7)
    Xtr = rng.standard_normal((400, 5)) * np.array([1.0, 10.0, 0.01, 100.0, 1.0])
    ytr = (rng.standard_normal(400) > 0).astype(float)
    w, b = _fit_logistic(Xtr, ytr, seed=7)
    # independent replication with TRAIN-only standardisation
    mu, sd = Xtr.mean(axis=0), Xtr.std(axis=0)
    sd = np.where(sd > 0, sd, 1.0)
    Xs = (Xtr - mu) / sd
    rng2 = np.random.default_rng(7)
    w2 = rng2.standard_normal(Xtr.shape[1]) * 0.01
    b2 = 0.0
    yy = ytr.astype(float)
    for _ in range(300):
        z = Xs @ w2 + b2
        p = 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))
        g = p - yy
        w2 -= 0.1 * (Xs.T @ g / len(yy) + 1e-3 * w2)
        b2 -= 0.1 * g.mean()
    replicate_ok = bool(np.allclose(w, w2, atol=1e-12) and abs(b - b2) < 1e-12)
    # detector sanity: global (train+test) standardisation WOULD give different w
    Xall = np.vstack([Xtr, Xtr * 50.0 + 500.0])
    mu_g, sd_g = Xall.mean(axis=0), Xall.std(axis=0)
    sd_g = np.where(sd_g > 0, sd_g, 1.0)
    Xs_g = (Xtr - mu_g) / sd_g
    rng3 = np.random.default_rng(7)
    w3 = rng3.standard_normal(Xtr.shape[1]) * 0.01
    b3 = 0.0
    for _ in range(300):
        z = Xs_g @ w3 + b3
        p = 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))
        g = p - yy
        w3 -= 0.1 * (Xs_g.T @ g / len(yy) + 1e-3 * w3)
        b3 -= 0.1 * g.mean()
    detector_differs = not np.allclose(w, w3, atol=1e-9)
    ok = replicate_ok and detector_differs
    return ok, (
        f"independent train-only replication matches _fit_logistic={replicate_ok}; "
        f"global-stats variant would differ (detector works)={detector_differs}"
    ), {"train_only_replication_matches": replicate_ok,
        "global_stats_would_differ": detector_differs}


def _sc_walk_forward_chronology() -> tuple[bool, str, dict]:
    from research_engine.features import compute_features
    from research_engine.ml_research import _fit_ridge

    import numpy as np

    from research_engine.features import FEATURE_CATALOG

    rows = _leakage_fixture(2400)
    payload = compute_features(rows, "5m")
    names = [k for k in FEATURE_CATALOG if k not in ("log_return", "simple_return", "vwap_session")]
    feats = payload["features"]
    horizon = 12
    X, y, keep = [], [], []
    close = [r["close"] for r in rows]
    for i in range(len(rows) - horizon):
        row = [feats[nm][i] for nm in names]
        if any(v is None for v in row):
            continue
        X.append(row)
        y.append(math.log(close[i + horizon] / close[i]))
        keep.append(i)
    X = np.array(X)
    y = np.array(y)
    keep = np.array(keep)
    max_lb = 50
    n = len(X)
    folds_total, folds_ok = 0, 0
    results = []
    for fold in range(3):
        test_start = int(n * (0.7 + 0.1 * fold))
        test_end = min(test_start + int(0.1 * n), n)
        purge = horizon + max_lb
        val_end = test_start - purge
        train_end = val_end - purge - int(0.1 * n)
        if train_end < 100:
            continue
        folds_total += 1
        mu = X[:train_end].mean(axis=0)
        sd = X[:train_end].std(axis=0)
        sd = np.where(sd > 0, sd, 1.0)
        w, b = _fit_ridge((X[:train_end] - mu) / sd, y[:train_end])
        pred = ((X[test_start:test_end] - mu) / sd) @ w + b
        diracc = float(np.mean((pred > 0) == (y[test_start:test_end] > 0)))
        last_train_label_bar = int(keep[train_end - 1]) + horizon
        first_test_feature_bar = int(keep[test_start]) - max_lb
        gap = first_test_feature_bar - last_train_label_bar
        ok_fold = gap > 0 and int(keep[train_end - 1]) < int(keep[test_start])
        folds_ok += int(ok_fold)
        results.append({"fold": fold, "test_directional_accuracy": round(diracc, 4),
                        "label_to_feature_gap_bars": gap, "disjoint": ok_fold})
    ok = folds_total >= 2 and folds_ok == folds_total
    return ok, (
        f"walk-forward folds={folds_total} all label/feature-disjoint={folds_ok == folds_total}; "
        f"detail={results} (synthetic fixture — no market skill implied)"
    ), {"folds": results}


# --------------------------------------------------------------------------
# Stage 7 — end-to-end adversarial
# --------------------------------------------------------------------------

def _sc_e2e_split_gap_correction() -> tuple[bool, str, dict]:
    with tempfile.TemporaryDirectory(prefix="v19s7_") as td:
        stack = _Stack(Path(td))
        stack.register("prov_a", "ACME", "XTST")
        bars = _session_bars(date(2027, 1, 4), close0=400.0, drift=-0.5)
        # split effective at bar 40 (market prints /4 from there in raw)
        for b in bars[40:]:
            for k in ("open", "high", "low", "close"):
                b[k] = b[k] / 4.0
            b["volume"] *= 4.0
        delivered = [b for i, b in enumerate(bars) if i != 25]  # one missing bar
        stack.add_provider("prov_a", _records("prov_a", "ACME", "XTST", "5m", delivered))
        rep = stack.ingest("prov_a")
        # duplicate delivery + late conflicting correction in a second run
        dup = _records("prov_a", "ACME", "XTST", "5m", delivered[:5])
        corr_bars = [dict(delivered[10])]
        corr_bars[0]["close"] += 3.0
        corr_bars[0]["high"] += 3.0
        corr = _records("prov_a", "ACME", "XTST", "5m", corr_bars, source_ref="correction:late")
        # second adapter instance with combined fixture under same provider id
        stack.registry.register(
            MockAdapter(dup + corr, capability=stack.registry.get("prov_a").capability()),
            replace=True,
        )
        rep2 = stack.ingest("prov_a", provider_symbol="ACME")
        sym = _engine_symbol(stack)
        ev = CorporateActionEvent(event_id="SPL", event_type="STOCK_SPLIT",
                                  instrument_id="EQ:XTST:ACME",
                                  effective_ts=bars[40]["ts"], price_factor=0.25)
        stack.engine.build_adjusted_series("EQ:XTST:ACME", "5m", [ev])
        stored = stack.stored(sym)
        adjusted = stack.provenance.query_adjusted(sym, "5m")
        q = stack.provenance.quarantine_summary()["by_reason"]
        per = rep["per_instrument"]["EQ:XTST:ACME"]
        adj_pre = adjusted[0]["close"] if adjusted else None
        ok = (len(stored) == 77 and per["missing_count"] == 1
              and rep2["accepted"] == 0 and rep2["duplicates_identical"] == 5
              and q.get("CONFLICT_WITH_STORED", 0) == 1
              and adj_pre is not None and abs(adj_pre - bars[0]["close"] / 4.0) < 1e-9
              and abs(stored[0]["close"] - bars[0]["close"]) < 1e-9)
        return ok, (
            f"split+gap+correction: stored={len(stored)} missing={per['missing_count']} "
            f"dupes={rep2['duplicates_identical']} correction quarantined="
            f"{q.get('CONFLICT_WITH_STORED', 0)}; raw first close={stored[0]['close']} "
            f"adjusted first close={adj_pre} (raw untouched)"
        ), {"stored_bars": len(stored), "missing_count": per["missing_count"],
            "second_run_duplicates": rep2["duplicates_identical"],
            "correction_quarantined": q.get("CONFLICT_WITH_STORED", 0),
            "raw_first_close": stored[0]["close"], "adjusted_first_close": adj_pre}


def _sc_e2e_symbol_change() -> tuple[bool, str, dict]:
    with tempfile.TemporaryDirectory(prefix="v19s7b_") as td:
        stack = _Stack(Path(td))
        bars = _session_bars(date(2027, 1, 4), bars=20)
        change_ts = bars[10]["ts"]
        stack.mapping.add_rename(SymbolRename("EQ:XTST:ACME", "OLDX", "ACME", change_ts))
        stack.register("prov_a", "OLDX", "XTST")
        stack.register("prov_a", "ACME", "XTST")
        recs = (_records("prov_a", "OLDX", "XTST", "5m", bars[:10])
                + _records("prov_a", "ACME", "XTST", "5m", bars[10:])
                + _records("prov_a", "ACME", "XTST", "5m", bars[10:12]))  # boundary duplicates
        stack.add_provider("prov_a", recs)
        rep = stack.ingest("prov_a")
        sym = _engine_symbol(stack)
        rows = stack.provenance.provenance_for("EQ:XTST:ACME", "5m", limit=100)
        symbols_seen = sorted({r["provider_symbol"] for r in rows})
        ev = CorporateActionEvent(event_id="REN", event_type="SYMBOL_CHANGE",
                                  instrument_id="EQ:XTST:ACME", effective_ts=change_ts,
                                  old_symbol="OLDX", new_symbol="ACME")
        adjusted, audit = AdjustmentEngine().apply(stack.stored(sym), [ev])
        ok = (rep["accepted"] == 20 and rep["duplicates_identical"] == 2
              and len(stack.stored(sym)) == 20
              and symbols_seen == ["ACME", "OLDX"]
              and audit[0].method == "symbol_change_no_price_adjustment"
              and all(a["close"] == b["close"] for a, b in zip(adjusted, stack.stored(sym))))
        return ok, (
            f"rename mid-series: accepted={rep['accepted']} duplicates={rep['duplicates_identical']}; "
            f"one engine symbol {sym}; provider symbols by era={symbols_seen}; rename audit factor 1.0"
        ), {"accepted": rep["accepted"], "duplicates": rep["duplicates_identical"],
            "engine_symbol": sym, "provider_symbols_by_era": symbols_seen}


# --------------------------------------------------------------------------
# Stage 8 — performance & reproducibility (measured, not claimed)
# --------------------------------------------------------------------------

def _sc_benchmarks() -> tuple[bool, str, dict]:
    with tempfile.TemporaryDirectory(prefix="v19s8_") as td:
        stack = _Stack(Path(td))
        stack.register("prov_a", "ACME", "XTST")
        bars = []
        base = _epoch(date(2026, 11, 1))  # 20,000 x 5m ends ~2027-01-10, before NOW_TS
        for i in range(20000):
            c = 100.0 + (i % 500) * 0.01
            bars.append({"ts": base + 300 * i, "open": c, "high": c + 0.1,
                         "low": c - 0.1, "close": c, "volume": 1000.0})
        stack.add_provider("prov_a", _records("prov_a", "ACME", "XTST", "5m", bars))
        size_before = (Path(stack.store.db_path).stat().st_size
                       + Path(stack.provenance.db_path).stat().st_size)
        t0 = time.perf_counter()
        rep = stack.ingest("prov_a", batch_size=2000)
        ingest_s = time.perf_counter() - t0
        size_after = (Path(stack.store.db_path).stat().st_size
                      + Path(stack.provenance.db_path).stat().st_size)
        # validation throughput (pure validator)
        sample = {"symbol": "XTST_ACME", "timeframe": "5m", "ts": base,
                  "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5,
                  "volume": 10.0, "source": "simulated", "quality": "simulated"}
        t0 = time.perf_counter()
        for _ in range(20000):
            validate_candle(sample)
        validate_s = time.perf_counter() - t0
        # mapping throughput
        t0 = time.perf_counter()
        for _ in range(20000):
            stack.mapping.resolve("prov_a", "ACME", "XTST")
        mapping_s = time.perf_counter() - t0
        # replay throughput + determinism over the stored (weekday-fallback
        # XSYN would be needed for calendar; XTST bars span unlisted dates ->
        # warn-mode session checks only; replay itself is calendar-free)
        rows = stack.stored(_engine_symbol(stack))
        t0 = time.perf_counter()
        sess = ReplaySession(rows, _engine_symbol(stack), "5m")
        while not sess.finished:
            sess.step(1000)
        replay_s = time.perf_counter() - t0
        h1 = sess.emission_hash
        sess2 = ReplaySession(rows, _engine_symbol(stack), "5m")
        while not sess2.finished:
            sess2.step(777)
        deterministic = (h1 == sess2.emission_hash)
        ev = {
            "ingest_records": rep["accepted"],
            "ingest_seconds": round(ingest_s, 4),
            "ingest_records_per_second": round(rep["accepted"] / max(ingest_s, 1e-9), 1),
            "validation_records_per_second": round(20000 / max(validate_s, 1e-9), 1),
            "mapping_resolutions_per_second": round(20000 / max(mapping_s, 1e-9), 1),
            "replay_bars": len(rows),
            "replay_seconds": round(replay_s, 4),
            "replay_bars_per_second": round(len(rows) / max(replay_s, 1e-9), 1),
            "db_growth_bytes": size_after - size_before,
            "replay_emission_hash": h1,
            "replay_deterministic": deterministic,
        }
        ok = rep["accepted"] == 20000 and deterministic and ingest_s > 0
        return ok, (
            f"20k ingest {ev['ingest_records_per_second']}/s; validate "
            f"{ev['validation_records_per_second']}/s; mapping "
            f"{ev['mapping_resolutions_per_second']}/s; replay "
            f"{ev['replay_bars_per_second']}/s deterministic={deterministic}; "
            f"db growth {ev['db_growth_bytes']} bytes (measured on this run)"
        ), ev


def _sc_resume_and_repeat_determinism() -> tuple[bool, str, dict]:
    def build(tmp: Path) -> _Stack:
        stack = _Stack(tmp)
        stack.register("prov_a", "ACME", "XTST")
        bars = _session_bars(date(2027, 1, 4)) + _session_bars(date(2027, 1, 5))
        stack.add_provider("prov_a", _records("prov_a", "ACME", "XTST", "5m", bars))
        return stack

    with tempfile.TemporaryDirectory(prefix="v19s8b_") as td1, \
            tempfile.TemporaryDirectory(prefix="v19s8c_") as td2:
        s1 = build(Path(td1))
        partial = s1.ingest("prov_a", limit=60)
        resumed = s1.engine.resume(partial["run_id"]).to_dict()
        sym = _engine_symbol(s1)
        rows1 = s1.stored(sym)
        s2 = build(Path(td2))
        full = s2.ingest("prov_a")
        rows2 = s2.stored(sym)
        hashes1 = sorted(r["content_hash"] for r in s1.provenance.provenance_for("EQ:XTST:ACME", "5m", limit=1000))
        hashes2 = sorted(r["content_hash"] for r in s2.provenance.provenance_for("EQ:XTST:ACME", "5m", limit=1000))
        ok = (partial["accepted"] == 60 and resumed["resumed_skipped"] == 60
              and resumed["accepted"] == 96 and rows1 == rows2 and hashes1 == hashes2
              and full["accepted"] == 156)
        return ok, (
            f"partial accepted={partial['accepted']}; resume skipped={resumed['resumed_skipped']} "
            f"accepted further={resumed['accepted']}; repeat-ingest stores identical="
            f"{rows1 == rows2}, content-hash sets identical={hashes1 == hashes2}"
        ), {"partial_accepted": partial["accepted"],
            "resume_skipped": resumed["resumed_skipped"],
            "resume_accepted": resumed["accepted"],
            "stores_identical": rows1 == rows2,
            "content_hashes_identical": hashes1 == hashes2}


# --------------------------------------------------------------------------
# Suite assembly + service
# --------------------------------------------------------------------------

_SCENARIO_DEFS = [
    ("S1.1", "raw_vs_adjusted", "Split: raw preserved, adjusted stored separately", _sc_split_preserved),
    ("S1.2", "raw_vs_adjusted", "Incorrectly adjusted delivery detected (basis-mix)", _sc_incorrect_adjustment_detected),
    ("S1.3", "raw_vs_adjusted", "Missing adjustment factor audited, never guessed", _sc_missing_factor_audited),
    ("S1.4", "raw_vs_adjusted", "Duplicate/conflicting corporate-action delivery applied once", _sc_duplicate_application_blocked),
    ("S1.5", "raw_vs_adjusted", "Identical values, wrong basis -> quarantined (D5)", _sc_mixed_basis_identical_values),
    ("S1.6", "raw_vs_adjusted", "Volume adjustment convention (split xN, dividend x1)", _sc_volume_convention),
    ("S2.1", "corporate_actions_replay", "All action types: deterministic, hand-verified factors", _sc_all_action_types),
    ("S2.2", "corporate_actions_replay", "No future-action leakage (announcement gating, D4)", _sc_no_future_action_leakage),
    ("S2.3", "corporate_actions_replay", "Adjusted-series replay chronological + prefix-safe", _sc_replay_adjusted_prefix),
    ("S2.4", "corporate_actions_replay", "Unsupported type & dateless event explicitly audited", _sc_unsupported_and_unknown_date),
    ("S3.1", "missing_5m", "Single + consecutive gaps enumerated, never fabricated", _sc_gap_enumeration),
    ("S3.2", "missing_5m", "Missing first/last intervals enumerated", _sc_missing_first_last),
    ("S3.3", "missing_5m", "Holiday != missing; early-close session; UNKNOWN stays UNKNOWN", _sc_holiday_earlyclose_unknown),
    ("S3.4", "missing_5m", "Zero-volume bar is data; gap-aware features (D9)", _sc_zero_volume_and_features),
    ("S4.1", "provider_conflicts", "Identical records from two providers: provenance for both", _sc_identical_both_providers),
    ("S4.2", "provider_conflicts", "Conflicting close: quarantine default, priority supersession logged (D6)", _sc_conflicting_close_and_priority),
    ("S4.3", "provider_conflicts", "Volume-only conflict vs shifted-timestamp non-conflict", _sc_volume_and_timestamp_differences),
    ("S4.4", "provider_conflicts", "Exchange separation never merged; late correction quarantined", _sc_exchange_separation_and_late_correction),
    ("S5.1", "late_out_of_order", "Event-time raw preserved vs receive-time recorded", _sc_event_vs_receive),
    ("S5.2", "late_out_of_order", "Out-of-order counted, stored chronological; future rejected", _sc_out_of_order_and_future),
    ("S5.3", "late_out_of_order", "Processor: stale/duplicate never fresh news; monotonic state (D10)", _sc_processor_late_behaviour),
    ("S5.4", "late_out_of_order", "Late bar does not rewrite earlier decisions (prefix invariant)", _sc_late_bar_decision_prefix),
    ("S6.1", "leakage_audit", "Feature prefix-invariance under future mutation (3 feature stacks)", _sc_feature_prefix_invariance),
    ("S6.2", "leakage_audit", "Purge disjointness: old overlap 63 bars -> new 0 (D7)", _sc_purge_disjointness),
    ("S6.3", "leakage_audit", "compare_models: label smuggling rejected, lookback purge (D8)", _sc_compare_models_guards),
    ("S6.4", "leakage_audit", "Scaler/standardisation fitted on train only (white-box replication)", _sc_scaler_train_only),
    ("S6.5", "leakage_audit", "Chronological walk-forward with disjoint folds", _sc_walk_forward_chronology),
    ("S7.1", "e2e_adversarial", "Split + missing bar + duplicates + late correction combined", _sc_e2e_split_gap_correction),
    ("S7.2", "e2e_adversarial", "Symbol change mid-series with duplicate boundary delivery", _sc_e2e_symbol_change),
    ("S8.1", "performance_reproducibility", "Measured ingest/validate/mapping/replay throughput + DB growth", _sc_benchmarks),
    ("S8.2", "performance_reproducibility", "Resume fast-forward + repeat-ingest determinism", _sc_resume_and_repeat_determinism),
]


def scenario_catalog() -> list[dict]:
    return [
        {"id": sid, "category": cat, "title": title, "classification": "synthetic_validation"}
        for sid, cat, title, _fn in _SCENARIO_DEFS
    ]


def run_validation_suite() -> dict:
    started = time.perf_counter()
    scenarios = [
        _scenario(sid, cat, title, _EXPECTED[sid], fn)
        for sid, cat, title, fn in _SCENARIO_DEFS
    ]
    by_cat: dict[str, dict] = {}
    for s in scenarios:
        bucket = by_cat.setdefault(s["category"], {"total": 0, "passed": 0, "failed": 0})
        bucket["total"] += 1
        bucket["passed" if s["status"] == "passed" else "failed"] += 1
    passed = sum(1 for s in scenarios if s["status"] == "passed")
    return {
        "classification": "synthetic_validation",
        "label": "SYNTHETIC VALIDATION — NOT REAL-MARKET PERFORMANCE",
        "started_at": NOW_TS,
        "duration_s": round(time.perf_counter() - started, 3),
        "summary": {
            "total": len(scenarios), "passed": passed,
            "failed": len(scenarios) - passed, "by_category": by_cat,
        },
        "scenarios": scenarios,
    }


_EXPECTED = {
    "S1.1": "Raw closes unchanged after adjustment build; adjusted first close = raw/4; post-split bars factor 1.0",
    "S1.2": "All 10 incorrectly-adjusted bars quarantined ADJUSTMENT_BASIS_MIX; accepted=0",
    "S1.3": "split_ratio_missing audit; adjusted == raw; inputs unmutated",
    "S1.4": "Duplicated event list adjusts exactly like single application; conflicting terms audited",
    "S1.5": "basis-mix quarantine (not duplicate) for identical values with adjusted basis",
    "S1.6": "Split multiplies pre-split volume by share factor; dividend leaves volume unchanged",
    "S2.1": "Two runs byte-identical; bar0 matches hand-computed cumulative factor; all methods audited",
    "S2.2": "As-of adjusted bar0 == raw (announcement gate); full-history differs (leak path closed)",
    "S2.3": "Replay emits all bars strictly ascending; emission hash reproducible",
    "S2.4": "Unknown type audited UNSUPPORTED with factor 1.0; dateless event audited missing_effective_date",
    "S3.1": "missing_count=4 with dataset_c_calendar basis; stored == delivered (no fabrication)",
    "S3.2": "missing_count=6 naming exactly the dropped first/last bars",
    "S3.3": "Holiday 0 expected; early-close 42 bars; post-close bar OUTSIDE_SESSION; unlisted date UNKNOWN",
    "S3.4": "Zero-volume bar stored; gaps metadata present; strict masks cross-gap return",
    "S4.1": "Second provider duplicates=10 accepted=0; provenance rows for BOTH providers",
    "S4.2": "Default: conflict quarantined, first provider kept. Priority: supersession + resolution log; downgrade refused",
    "S4.3": "Volume-only diff conflicts; different timestamp is a different key (both kept)",
    "S4.4": "Two exchanges same ticker -> two engine symbols; wrong exchange UNMAPPED; correction quarantined",
    "S5.1": "original_ts_raw (ms) and retrieved_at both preserved in provenance",
    "S5.2": "out_of_order>0, stored ascending, future bar FUTURE_TIMESTAMP quarantine",
    "S5.3": "Duplicate/stale classified stale & not evaluated; state monotonic; freshness correct",
    "S5.4": "Snapshot values before insertion point identical; early decision ids unchanged",
    "S6.1": "Prefix features byte-identical after future mutation in all three feature stacks",
    "S6.2": "Old purge overlap 63 bars; new purge overlap 0; walk-forward purge=123 integrity ok",
    "S6.3": "Smuggled label columns never adopted; purge_rows == horizon + max lookback",
    "S6.4": "Train-only standardisation replication matches; global-stats variant differs",
    "S6.5": "Every fold: last train label bar < first test feature bar (disjoint)",
    "S7.1": "77 stored, 1 missing, 5 duplicates, 1 correction quarantined; raw untouched, adjusted correct",
    "S7.2": "20 accepted, 2 duplicates, single engine symbol, both provider symbols in provenance",
    "S8.1": "20,000 records ingested; replay deterministic (identical emission hash twice)",
    "S8.2": "Resume skips exactly the 60 completed bars; repeat ingest byte-identical stores/hashes",
}


class ValidationService:
    """Runs the adversarial suite and persists each run in the provenance
    sidecar (validation_runs table) for the dashboard/REST read models."""

    def __init__(self, historical_service) -> None:
        self.historical = historical_service

    def run_suite(self) -> dict:
        self.historical._ensure()
        provenance = self.historical.provenance
        run_id = provenance.start_validation_run(now_ts=NOW_TS)
        payload = run_validation_suite()
        payload["run_id"] = run_id
        summary = dict(payload["summary"])
        summary["run_id"] = run_id
        provenance.finish_validation_run(
            run_id,
            status="completed" if summary["failed"] == 0 else "completed_with_failures",
            summary=summary, results=payload, now_ts=NOW_TS,
        )
        return payload

    def latest(self) -> dict | None:
        self.historical._ensure()
        return self.historical.provenance.latest_validation_run()

    def overview(self) -> dict:
        latest = self.latest()
        return {
            "classification": "synthetic_validation",
            "label": "SYNTHETIC VALIDATION — NOT REAL-MARKET PERFORMANCE",
            "scenario_catalog": scenario_catalog(),
            "scenario_count": len(_SCENARIO_DEFS),
            "latest_run": (latest.get("summary") if latest else None),
            "latest_run_id": (latest.get("run_id") if latest else None),
        }
