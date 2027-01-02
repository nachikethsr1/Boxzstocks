"""Corporate-action foundation (V1.8 §6).

Splits, reverse splits, bonus issues, dividends, rights issues and symbol
changes, with adjusted and unadjusted series kept strictly separate:
``AdjustmentEngine.apply`` is a pure function — it returns *new* adjusted
candles plus a complete audit trail and never mutates its inputs. Original
(stored) prices are never overwritten; adjusted series are persisted to a
separate table by the pipeline.

Adjustment convention: backward adjustment. A bar before an event's
effective timestamp is multiplied by the product of factors of all events
at/after it (standard adjusted-close semantics). Every factor is recorded
with before/after cumulative values so calculations are auditable.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATASET_C_ROOT = REPO_ROOT / "STOCKMIND_DATA_PREPARATION" / "prepared_dataset_c"
DEFAULT_DATASET_B_ROOT = REPO_ROOT / "STOCKMIND_DATA_PREPARATION" / "prepared_dataset_b"

_SPLIT_TYPES = {"STOCK_SPLIT", "REVERSE_SPLIT", "BONUS_ISSUE", "BONUS", "SPLIT"}
_CASH_TYPES = {"DIVIDEND", "DIVIDEND_ADJUSTMENT", "CASH_DIVIDEND"}
_RIGHTS_TYPES = {"RIGHTS_ISSUE", "RIGHTS"}
_RENAME_TYPES = {"SYMBOL_CHANGE", "COMPANY_NAME_CHANGE"}


@dataclass
class CorporateActionEvent:
    event_id: str
    event_type: str  # normalized upper-case
    instrument_id: str = ""  # canonical Dataset C / B id when known
    symbol: str = ""  # engine/prepared symbol when known
    effective_ts: int | None = None  # epoch seconds (first adjusted trading instant)
    effective_date: str = ""  # ISO date fallback
    # V1.9 D4: when the action became public. Point-in-time (as-of) adjustment
    # must never apply an event before its announcement — otherwise a
    # not-yet-announced split/dividend leaks into earlier decisions.
    announcement_ts: int | None = None
    price_factor: float | None = None  # precomputed for splits/bonus; computed for dividend/rights
    share_factor: float | None = None  # volume multiplier (splits only)
    cash_amount: float | None = None  # dividend per share
    rights_ratio: float | None = None  # new shares per existing share
    subscription_price: float | None = None
    old_symbol: str = ""
    new_symbol: str = ""
    source_ref: str = ""
    dataset_classification: str = "unknown"
    raw: dict = field(default_factory=dict)

    def ex_ts(self) -> int | None:
        if self.effective_ts is not None:
            return int(self.effective_ts)
        if self.effective_date:
            try:
                dt = datetime.fromisoformat(self.effective_date[:10]).replace(tzinfo=timezone.utc)
                return int(dt.timestamp())
            except ValueError:
                return None
        return None


@dataclass(frozen=True)
class AdjustmentAuditEntry:
    event_id: str
    event_type: str
    ex_ts: int | None
    factor_before: float  # cumulative factor on bars just before the event
    factor_after: float  # cumulative factor on bars at/after the event
    method: str
    detail: str


_NUMBER_WORDS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11,
    "twelve": 12, "fifteen": 15, "twenty": 20, "hundred": 100,
}


def _number_token(token: str) -> float | None:
    token = token.strip().lower()
    if token in _NUMBER_WORDS:
        return float(_NUMBER_WORDS[token])
    try:
        return float(token)
    except ValueError:
        return None


def parse_split_factor(description: str) -> float | None:
    """Parse 'ten-for-one' / '4-for-1' / '2:1' style descriptions.
    Returns the price factor (new shares per old share -> 1/ratio), or None
    when the text is not parseable (never guessed)."""
    text = (description or "").lower()
    match = re.search(r"([a-z0-9.]+)\s*[- ]for[- ]\s*([a-z0-9.]+)", text)
    if match:
        new = _number_token(match.group(1))
        old = _number_token(match.group(2))
        if new and old:
            return old / new
    match = re.search(r"(\d+(?:\.\d+)?)\s*:\s*(\d+(?:\.\d+)?)\s+bonus", text)
    if match:
        held, free = float(match.group(1)), float(match.group(2))
        return held / (held + free)
    return None


def parse_cash_amount(description: str) -> float | None:
    match = re.search(r"\$?\s*(\d+(?:\.\d+)?)\s*(?:per share|/share)?", description or "")
    if match and "dividend" in (description or "").lower():
        try:
            return float(match.group(1))
        except ValueError:
            return None
    return None


class AdjustmentEngine:
    """Pure adjusted-series computation with a full audit trail."""

    def _event_factor(self, event: CorporateActionEvent, candles: list[dict], ex_ts: int):
        """Return (price_factor, volume_factor, method, detail)."""
        etype = event.event_type.upper()
        if etype in _SPLIT_TYPES:
            if event.price_factor is None:
                return None, None, "split_ratio_missing", "split/bonus event carries no price factor; skipped (not guessed)"
            pf = float(event.price_factor)
            vf = float(event.share_factor) if event.share_factor else (1.0 / pf if pf else 1.0)
            return pf, vf, "split_bonus_factor", f"price_factor={pf:g} share_factor={vf:g}"
        if etype in _CASH_TYPES:
            if event.cash_amount is None:
                return None, None, "dividend_amount_missing", "dividend event carries no cash amount; skipped"
            prev_close = None
            for candle in reversed(candles):
                if int(candle["ts"]) < ex_ts:
                    prev_close = float(candle["close"])
                    break
            if prev_close is None or prev_close <= 0:
                return None, None, "dividend_no_prior_close", "no prior bar to derive the dividend factor; skipped"
            cash = float(event.cash_amount)
            if cash >= prev_close:
                return None, None, "dividend_invalid", f"cash {cash} >= prior close {prev_close}; skipped"
            pf = 1.0 - cash / prev_close
            return pf, 1.0, "dividend_adjusted_close", f"factor=1-{cash:g}/{prev_close:g}={pf:.10g}"
        if etype in _RIGHTS_TYPES:
            if event.rights_ratio is None or event.subscription_price is None:
                return None, None, "rights_terms_missing", "rights event lacks ratio/subscription price; skipped"
            prev_close = None
            for candle in reversed(candles):
                if int(candle["ts"]) < ex_ts:
                    prev_close = float(candle["close"])
                    break
            if prev_close is None or prev_close <= 0:
                return None, None, "rights_no_prior_close", "no prior bar for TERP factor; skipped"
            ratio = float(event.rights_ratio)
            sub = float(event.subscription_price)
            terp = (prev_close + ratio * sub) / (1.0 + ratio)
            pf = terp / prev_close
            return pf, 1.0, "rights_terp", f"TERP=({prev_close:g}+{ratio:g}*{sub:g})/(1+{ratio:g})={terp:.10g} factor={pf:.10g}"
        if etype in _RENAME_TYPES:
            return 1.0, 1.0, "symbol_change_no_price_adjustment", f"{event.old_symbol or '?'}->{event.new_symbol or '?'}; prices unchanged"
        return 1.0, 1.0, "no_price_adjustment", f"UNSUPPORTED event type {etype}: recorded for audit; no price factor applied — verify the type is understood before trusting any adjusted series"

    def apply(self, candles: list[dict], events: list[CorporateActionEvent],
              as_of_ts: int | None = None):
        """Return (adjusted_candles, audit). Inputs are never mutated;
        output candles are new dicts in the same ascending ts order.

        V1.9 D3: duplicate deliveries of the same event (same non-empty
        ``event_id``) are applied ONCE; later copies are audited as
        ``duplicate_event_skipped`` instead of compounding the factor.

        V1.9 D4: with ``as_of_ts`` set (point-in-time adjustment for
        decisions/features computed at that instant), events whose
        announcement is after ``as_of_ts`` are excluded and audited as
        ``not_announced_as_of``. Events with unknown announcement time are
        treated as announced at their effective time (documented
        limitation — vendor files without announcement dates cannot do
        better)."""
        ordered = sorted((dict(c) for c in candles), key=lambda c: int(c["ts"]))
        prepared: list[tuple[int, CorporateActionEvent, float, float, str, str]] = []
        audit: list[AdjustmentAuditEntry] = []
        pending_notes: list[tuple[CorporateActionEvent, int | None, str, str]] = []
        seen_event_keys: dict = {}
        for event in events:
            ex_ts = event.ex_ts()
            # -- V1.9 D3: duplicate event delivery --------------------------
            terms = (
                event.event_type.upper(), ex_ts, event.price_factor,
                event.cash_amount, event.rights_ratio, event.subscription_price,
                event.old_symbol, event.new_symbol,
            )
            dup_key = event.event_id if event.event_id else terms
            if dup_key in seen_event_keys:
                if seen_event_keys[dup_key] == terms:
                    pending_notes.append((
                        event, ex_ts, "duplicate_event_skipped",
                        f"duplicate delivery of event {event.event_id or dup_key!r}; factor applied once only",
                    ))
                else:
                    pending_notes.append((
                        event, ex_ts, "duplicate_event_conflict_skipped",
                        f"event {event.event_id!r} redelivered with DIFFERENT terms "
                        f"(first: {seen_event_keys[dup_key]!r}, duplicate: {terms!r}); "
                        "first delivery applied, conflicting copy skipped and audited",
                    ))
                continue
            seen_event_keys[dup_key] = terms
            # -- V1.9 D4: point-in-time announcement gate -------------------
            if as_of_ts is not None:
                announced = event.announcement_ts if event.announcement_ts is not None else ex_ts
                if announced is not None and announced > as_of_ts:
                    pending_notes.append((
                        event, ex_ts, "not_announced_as_of",
                        f"event announced at {announced} is after as_of {as_of_ts}; "
                        "excluded from point-in-time adjustment (no future leakage)",
                    ))
                    continue
            if ex_ts is None:
                pending_notes.append((event, None, "missing_effective_date", "event has no usable effective date; skipped"))
                continue
            pf, vf, method, detail = self._event_factor(event, ordered, ex_ts)
            if pf is None:
                pending_notes.append((event, ex_ts, method, detail))
                continue
            prepared.append((ex_ts, event, pf, vf, method, detail))
        prepared.sort(key=lambda item: item[0])

        # suffix cumulative products (for audit before/after values)
        suffix_before: dict[int, float] = {}
        running = 1.0
        after_by_index: dict[int, float] = {}
        for idx in range(len(prepared) - 1, -1, -1):
            after_by_index[idx] = running
            running *= prepared[idx][2]
            suffix_before[idx] = running
        for idx, (ex_ts, event, pf, _vf, method, detail) in enumerate(prepared):
            audit.append(AdjustmentAuditEntry(
                event_id=event.event_id,
                event_type=event.event_type.upper(),
                ex_ts=ex_ts,
                factor_before=suffix_before[idx],
                factor_after=after_by_index[idx],
                method=method,
                detail=detail,
            ))
        for event, ex_ts, method, detail in pending_notes:
            audit.append(AdjustmentAuditEntry(
                event_id=event.event_id,
                event_type=event.event_type.upper(),
                ex_ts=ex_ts,
                factor_before=1.0,
                factor_after=1.0,
                method=method,
                detail=detail,
            ))

        adjusted: list[dict] = []
        for candle in ordered:
            ts = int(candle["ts"])
            price_factor = 1.0
            volume_factor = 1.0
            for ex_ts, _event, pf, vf, _m, _d in prepared:
                if ex_ts > ts:
                    price_factor *= pf
                    volume_factor *= vf
            out = dict(candle)
            if price_factor != 1.0:
                for key in ("open", "high", "low", "close"):
                    out[key] = float(candle[key]) * price_factor
            if volume_factor != 1.0:
                out["volume"] = float(candle["volume"]) * volume_factor
            out["adjustment_factor"] = price_factor
            adjusted.append(out)
        audit.sort(key=lambda a: (a.ex_ts is None, a.ex_ts or 0, a.event_id))
        return adjusted, audit


def events_for(events: list[CorporateActionEvent], instrument_id=None, symbol=None):
    out = []
    for event in events:
        if instrument_id is not None and event.instrument_id == instrument_id:
            out.append(event)
        elif symbol is not None and event.symbol == symbol:
            out.append(event)
    return out


def load_dataset_c_events(root: str | Path = DEFAULT_DATASET_C_ROOT) -> list[CorporateActionEvent]:
    """Dataset C corporate_events.csv -> events. Split/bonus ratios are
    parsed from descriptions; unparseable ratios stay None (engine audits
    the skip rather than guessing)."""
    path = Path(root) / "corporate_events.csv"
    events: list[CorporateActionEvent] = []
    if not path.is_file():
        return events
    with open(path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            etype = (row.get("event_type") or "").strip().upper()
            desc = row.get("event_description") or ""
            price_factor = parse_split_factor(desc) if etype in _SPLIT_TYPES else None
            cash = parse_cash_amount(desc) if etype in _CASH_TYPES else None
            # V1.9 D4: Dataset C carries announcement_date — preserve it so
            # point-in-time adjustment can gate on announcement time.
            announcement_ts = None
            announced_raw = (row.get("announcement_date") or "").strip()
            if announced_raw:
                try:
                    announcement_ts = int(datetime.fromisoformat(announced_raw[:10]).replace(tzinfo=timezone.utc).timestamp())
                except ValueError:
                    announcement_ts = None
            events.append(CorporateActionEvent(
                event_id=row["event_id"].strip(),
                event_type=etype,
                instrument_id=row.get("instrument_id", "").strip(),
                effective_ts=None,
                effective_date=row.get("effective_date", "").strip(),
                announcement_ts=announcement_ts,
                price_factor=price_factor,
                cash_amount=cash,
                source_ref=row.get("official_source_url", "").strip(),
                dataset_classification="C",
                raw=dict(row),
            ))
    return events


def load_dataset_b_events(root: str | Path = DEFAULT_DATASET_B_ROOT) -> list[CorporateActionEvent]:
    """Prepared Dataset B synthetic events. The `simulated_adjustment`
    field (e.g. 'price_factor=0.25;share_factor=4') is parsed exactly."""
    path = Path(root) / "synthetic_corporate_events_prepared.csv"
    events: list[CorporateActionEvent] = []
    if not path.is_file():
        return events
    with open(path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            factors: dict[str, float] = {}
            for piece in (row.get("simulated_adjustment") or "").split(";"):
                if "=" in piece:
                    key, _, value = piece.partition("=")
                    try:
                        factors[key.strip()] = float(value.strip())
                    except ValueError:
                        pass
            iso = (row.get("event_timestamp") or "").strip()
            ts = None
            if iso:
                try:
                    ts = int(datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp())
                except ValueError:
                    ts = None
            events.append(CorporateActionEvent(
                event_id=row["event_id"].strip(),
                event_type=(row.get("event_type") or "").strip().upper(),
                instrument_id=row.get("instrument_id_original", "").strip(),
                symbol=row.get("symbol", "").strip().upper(),
                effective_ts=ts,
                price_factor=factors.get("price_factor"),
                share_factor=factors.get("share_factor"),
                source_ref=f"dataset_b:{path.name}",
                dataset_classification="B",
                raw=dict(row),
            ))
    return events
