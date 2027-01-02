#!/usr/bin/env python3
"""Prepare STOCKMIND V1.7 Datasets B and C for the existing codebase.

Adapter rules (every transformation is logged in repair_logs/):
  R1  Instrument mapping SYN:XSYN:Fnnnn -> SYNTHFnnnn. Reason: repo symbol
      pattern ^[A-Z][A-Z0-9._-]{0,11}$ rejects ':' and >12 chars. The mapping
      is bijective and written to instrument_mapping_b.csv.
  R2  ISO-8601 UTC -> epoch seconds (repo ts convention). Original UTC text
      retained in timestamp_utc columns. No timestamp information lost.
  R3  source/quality relabelled to simulated/simulated (repo enums; the CSV
      parser would force quality=observed, which is wrong for generated bars;
      V1.3 synthetic precedent). Original data_source kept in provenance sidecar.
  R4  Evaluation-only columns (scenario_id, market_regime) stripped from
      engine-facing candle files; preserved in provenance sidecars (leakage guard).
  R5  Observation events: faithful copy (duplicates and empty bid/ask preserved
      deliberately — dedupe/absence handling is consumer behaviour under test).
  R6  Quality-case fixtures: defects NOT repaired (they are the test input);
      instrument ids mapped only where the original id is a known synthetic id.
  R7  Daily bars keep 00:00Z epoch (repo bar-open convention). Visibility note:
      a daily bar is only complete at 16:00Z per the dataset dictionary —
      bar-index-causal replay is unaffected; intraday consumers must not use it early.
  R8  Dataset C: NO value or status repairs. SOURCE_PENDING/REVIEW flavours are
      preserved verbatim; ambiguities (partial dates) are annotated, not altered.

Originals under STOCKMIND_DATA_PREPARATION/original_inventory/ are never modified.
Outputs: prepared_dataset_b/, prepared_dataset_c/, quarantined_records/, repair_logs/.
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import re
import sys
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from data.ingestion.candles import validate_candle  # noqa: E402

PKG = REPO / "STOCKMIND_DATA_PREPARATION/original_inventory/extracted/STOCKMIND_V17_DATASETS"
B = PKG / "DATASET_B_SYNTHETIC"
C = PKG / "DATASET_C_INSTRUMENT_INTELLIGENCE"
OUTB = REPO / "STOCKMIND_DATA_PREPARATION/prepared_dataset_b"
OUTC = REPO / "STOCKMIND_DATA_PREPARATION/prepared_dataset_c"
QUAR = REPO / "STOCKMIND_DATA_PREPARATION/quarantined_records"
LOGS = REPO / "STOCKMIND_DATA_PREPARATION/repair_logs"
UTC = dt.timezone.utc
SYN_RE = re.compile(r"^SYN:XSYN:F(\d{4})$")

repair_log: list[dict] = []


def log(rule, detail, affected):
    repair_log.append({"rule": rule, "detail": detail, "affected_records": affected})
    print(f"[{rule}] {detail} (affected: {affected})")


def read_rows(path):
    with open(path, newline="", encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def write_rows(path, header, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


def epoch(iso_text):
    t = dt.datetime.strptime(iso_text, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=UTC)
    return int(t.timestamp()), iso_text


def map_symbol(instrument_id):
    m = SYN_RE.match(instrument_id or "")
    return f"SYNTHF{m.group(1)}" if m else ""


def prepare_candles(fname, timeframe, out_name):
    src = read_rows(B / fname)
    prepared, quarantine = [], []
    for r in src:
        sym = map_symbol(r["instrument_id"])
        try:
            ts, _ = epoch(r["timestamp"])
        except (ValueError, TypeError) as exc:
            quarantine.append([r["instrument_id"], r["timestamp"], "", "", "", "", "", timeframe, f"timestamp parse: {exc}"])
            continue
        candle = {"symbol": sym, "ts": ts, "timeframe": timeframe,
                  "open": float(r["open"]), "high": float(r["high"]), "low": float(r["low"]),
                  "close": float(r["close"]), "volume": float(r["volume"]),
                  "source": "simulated", "quality": "simulated"}
        err = validate_candle(candle)
        if err:
            quarantine.append([r["instrument_id"], r["timestamp"], r["open"], r["high"], r["low"], r["close"], r["volume"], timeframe, err])
            continue
        prepared.append([sym, ts, r["timestamp"], r["open"], r["high"], r["low"], r["close"], r["volume"], timeframe])
    prepared.sort(key=lambda x: (x[0], x[1]))
    write_rows(OUTB / out_name,
               ["symbol", "ts", "timestamp_utc", "open", "high", "low", "close", "volume", "timeframe"],
               prepared)
    if quarantine:
        write_rows(QUAR / f"b_candles_{timeframe}_quarantine.csv",
                   ["instrument_id", "timestamp", "open", "high", "low", "close", "volume", "timeframe", "reason"], quarantine)
    return len(src), len(prepared), len(quarantine)


def main():
    for d in (OUTB, OUTC, QUAR, LOGS, OUTB / "evaluation"):
        d.mkdir(parents=True, exist_ok=True)

    defs = json.loads((B / "synthetic_scenario_definitions.json").read_text())["scenarios"]
    mapping = [[d["instrument_id"], map_symbol(d["instrument_id"]), d["scenario_id"], d["scenario_type"], "true"]
               for d in sorted(defs, key=lambda x: x["instrument_id"])]
    write_rows(OUTB / "instrument_mapping_b.csv",
               ["instrument_id_original", "symbol_prepared", "scenario_id", "scenario_type", "synthetic_flag"], mapping)
    log("R1", "Instrument mapping SYN:XSYN:Fnnnn -> SYNTHFnnnn written (bijective)", len(mapping))

    n_in, n_out, n_q = prepare_candles("synthetic_daily_ohlcv.csv", "1d", "candles_1d_prepared.csv")
    log("R2+R3+R4+R7", f"Daily candles prepared (epoch ts, simulated/simulated, eval columns stripped, 00:00Z kept); valid={n_out} quarantined={n_q}", n_out)
    n_in5, n_out5, n_q5 = prepare_candles("synthetic_5m_ohlcv.csv", "5m", "candles_5m_prepared.csv")
    log("R2+R3+R4", f"5m candles prepared; valid={n_out5} quarantined={n_q5}", n_out5)
    assert n_out + n_out5 + n_q + n_q5 == n_in + n_in5

    prov = [[m[1], m[0], m[2], "SYNTHETIC_STOCKMIND_GEN_1", "true"] for m in mapping]
    write_rows(OUTB / "provenance_b_instruments.csv",
               ["symbol_prepared", "instrument_id_original", "scenario_id", "data_source_original", "synthetic_flag"], prov)
    log("R4", "Provenance sidecar written (evaluation-only columns never enter engine-facing files)", len(prov))

    # observation events: faithful copy with mapped symbol + epoch columns
    ev_src = read_rows(B / "synthetic_observation_events.csv")
    ev_out, ev_q = [], []
    for r in ev_src:
        sym = map_symbol(r["instrument_id"])
        try:
            ets, _ = epoch(r["event_timestamp"])
            rts, _ = epoch(r["receive_timestamp"])
        except (ValueError, TypeError) as exc:
            ev_q.append([r["event_id"], r["instrument_id"], r["event_timestamp"], r["receive_timestamp"], f"timestamp parse: {exc}"])
            continue
        if rts < ets:
            ev_q.append([r["event_id"], r["instrument_id"], r["event_timestamp"], r["receive_timestamp"], "receive before event"])
            continue
        ev_out.append([r["event_id"], sym, r["instrument_id"], ets, rts, r["event_timestamp"], r["receive_timestamp"],
                       r["event_type"], r["last_trade_price"], r["bid_price"], r["ask_price"], r["trade_volume"], r["spread"]])
    write_rows(OUTB / "observation_events_prepared.csv",
               ["event_id", "symbol", "instrument_id_original", "event_ts", "receive_ts", "event_timestamp_utc",
                "receive_timestamp_utc", "event_type", "last_trade_price", "bid_price", "ask_price", "trade_volume", "spread"],
               ev_out)
    if ev_q:
        write_rows(QUAR / "b_observation_events_quarantine.csv",
                   ["event_id", "instrument_id", "event_timestamp", "receive_timestamp", "reason"], ev_q)
    log("R5", f"Observation events prepared faithfully (order, duplicates, empties preserved); valid={len(ev_out)} quarantined={len(ev_q)}", len(ev_out))

    # quality-case fixtures: verbatim defects, id mapped only if known
    qc_src = read_rows(B / "synthetic_data_quality_cases.csv")
    qc_out = []
    for r in qc_src:
        qc_out.append([r["case_id"], r["issue_type"], r["instrument_id"], map_symbol(r["instrument_id"]), r["timestamp"],
                       r["expected_validation_result"], r["description"], r["scenario_id"], r["synthetic_flag"],
                       r["open"], r["high"], r["low"], r["close"], r["volume"], r["timeframe"], r["injection_action"]])
    write_rows(OUTB / "quality_cases_prepared.csv",
               ["case_id", "issue_type", "instrument_id_original", "symbol_prepared", "timestamp", "expected_validation_result",
                "description", "scenario_id", "synthetic_flag", "open", "high", "low", "close", "volume", "timeframe", "injection_action"],
               qc_out)
    log("R6", "Quality-case fixtures copied verbatim (defects intact); symbol_prepared filled only for known ids",
        sum(1 for r in qc_out if r[3]))

    corp_src = read_rows(B / "synthetic_corporate_events.csv")
    write_rows(OUTB / "synthetic_corporate_events_prepared.csv",
               ["event_id", "symbol", "instrument_id_original", "event_type", "event_timestamp", "description", "simulated_adjustment", "scenario_id", "synthetic_flag"],
               [[r["event_id"], map_symbol(r["instrument_id"]), r["instrument_id"], r["event_type"], r["event_timestamp"],
                 r["description"], r["simulated_adjustment"], r["scenario_id"], r["synthetic_flag"]] for r in corp_src])
    log("R1", "Synthetic corporate events prepared (fictional labels preserved verbatim)", len(corp_src))

    # evaluation-only harness files
    reg_src = read_rows(B / "synthetic_market_regimes.csv")
    write_rows(OUTB / "evaluation" / "market_regimes_prepared.csv",
               ["scenario_id", "symbol", "instrument_id_original", "start_timestamp", "end_timestamp", "regime_label", "volatility_label", "trend_label", "synthetic_flag"],
               [[r["scenario_id"], map_symbol(r["instrument_id"]), r["instrument_id"], r["start_timestamp"], r["end_timestamp"],
                 r["regime_label"], r["volatility_label"], r["trend_label"], r["synthetic_flag"]] for r in reg_src])
    for fn in ("synthetic_scenario_definitions.json", "synthetic_expected_behaviour.json", "synthetic_generation_manifest.json"):
        (OUTB / "evaluation" / fn).write_bytes((B / fn).read_bytes())
    log("R4", "Evaluation harness files copied to evaluation/ (definitions, expected behaviour, regimes, manifest)", len(reg_src))

    # ---- Dataset C: verbatim copies + annotations only (R8) ----
    pending_rows, annotation_rows = [], []
    for fn in ("instruments.csv", "companies.csv", "exchanges.csv", "corporate_events.csv", "trading_calendars.csv", "data_sources.csv"):
        raw = (C / fn).read_bytes()
        (OUTC / fn).write_bytes(raw)  # byte-identical copy; no value/status changes
    (OUTC / "research_notes.md").write_bytes((C / "research_notes.md").read_bytes())
    (OUTC / "verification_report.json").write_bytes((C / "verification_report.json").read_bytes())

    def rid(r):
        return r.get("instrument_id") or r.get("company_id") or r.get("event_id") or r.get("source_id") or r.get("exchange_code") or "?"

    for fn in ("instruments.csv", "companies.csv", "corporate_events.csv", "data_sources.csv", "exchanges.csv"):
        for r in read_rows(C / fn):
            if r["verification_status"] == "SOURCE_PENDING":
                pending_rows.append([fn, rid(r), r["verification_status"], r.get("pending_fields", ""), "preserved verbatim; never upgraded"])
    for r in read_rows(C / "instruments.csv"):
        v = r["source_document_date"]
        if v and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
            precision = "month" if re.fullmatch(r"\d{4}-\d{2}", v) else ("year" if re.fullmatch(r"\d{4}", v) else "annotated")
            annotation_rows.append([r["instrument_id"], "source_document_date", v, f"not full YYYY-MM-DD (precision={precision})", "NONE - preserved verbatim; precision annotated"])
        if r["instrument_id"] == "IDX:SPDJI:SPX":
            annotation_rows.append([r["instrument_id"], "exchange_code", r["exchange_code"], "empty: index provider SPDJI has no exchanges.csv row", "NONE - preserved verbatim"])
        if r["symbol"] == "BRK.B":
            annotation_rows.append([r["instrument_id"], "symbol", r["symbol"], "dot symbol; resolve by (exchange_code, symbol); vendor alias BRK-B exists", "NONE - preserved verbatim"])
    cal_pending = sum(1 for r in read_rows(C / "trading_calendars.csv") if r["verification_status"] == "SOURCE_PENDING")
    annotation_rows.append(["trading_calendars:IDX:XNAS batch", "verification_status", "SOURCE_PENDING",
                            f"{cal_pending} XNAS 2027 rows lack official_source_url (calendar source pending)", "NONE - preserved verbatim"])
    write_rows(OUTC / "metadata_pending_records.csv",
               ["table", "record_id", "verification_status", "pending_fields", "action"], pending_rows)
    write_rows(OUTC / "metadata_annotations.csv",
               ["record_id", "field", "original_value", "issue", "action_taken"], annotation_rows)
    n_c = sum(len(read_rows(C / f)) for f in ("instruments.csv", "companies.csv", "exchanges.csv", "corporate_events.csv", "trading_calendars.csv", "data_sources.csv"))
    log("R8", f"Dataset C copied byte-identical ({n_c} records); {len(pending_rows)} SOURCE_PENDING records listed, {len(annotation_rows)} annotations; zero values/statuses changed", n_c)

    # ---- self-verification: prepared candles re-validate; values preserved ----
    def check_prepared(fname, src_fname, tf):
        prep = read_rows(OUTB / fname)
        bad = []
        for r in prep:
            candle = {"symbol": r["symbol"], "ts": int(r["ts"]), "timeframe": tf,
                      "open": float(r["open"]), "high": float(r["high"]), "low": float(r["low"]),
                      "close": float(r["close"]), "volume": float(r["volume"]),
                      "source": "simulated", "quality": "simulated"}
            err = validate_candle(candle)
            if err:
                bad.append((r["symbol"], r["ts"], err))
        orig = {}
        for r in read_rows(B / src_fname):
            orig[(r["instrument_id"], r["timestamp"])] = (r["open"], r["high"], r["low"], r["close"], r["volume"])
        inv = {m[1]: m[0] for m in mapping}
        drift = []
        for r in prep:
            key = (inv[r["symbol"]], r["timestamp_utc"])
            if orig.get(key) != (r["open"], r["high"], r["low"], r["close"], r["volume"]):
                drift.append(key)
        return len(prep), bad, drift

    ver = {}
    for fname, srcf, tf in (("candles_1d_prepared.csv", "synthetic_daily_ohlcv.csv", "1d"),
                            ("candles_5m_prepared.csv", "synthetic_5m_ohlcv.csv", "5m")):
        n, bad, drift = check_prepared(fname, srcf, tf)
        ver[fname] = {"rows": n, "validate_failures": len(bad), "value_drift_vs_original": len(drift)}
        assert not bad and not drift, (fname, bad[:3], drift[:3])
    log("VERIFY", "Prepared candles re-validated with repo validate_candle; OHLCV tokens byte-identical to originals", ver["candles_1d_prepared.csv"]["rows"] + ver["candles_5m_prepared.csv"]["rows"])

    payload = {"rules": repair_log, "verification": ver,
               "quarantined": {"b_candles_1d": n_q, "b_candles_5m": n_q5, "b_events": len(ev_q), "c_records": 0},
               "note": "Dataset C: zero repairs (annotations only). Dataset B quality-case defects intentionally unrepaired."}
    (LOGS / "repair_log.json").write_text(json.dumps(payload, indent=1) + "\n")
    md = ["# Repair log (STOCKMIND data preparation)", "",
          "Originals in `original_inventory/` were never modified. Every transformation below is also in `repair_log.json`.", ""]
    for e in repair_log:
        md.append(f"- **{e['rule']}** — {e['detail']} (affected: {e['affected_records']})")
    md += ["", "## Quarantine summary",
           f"- B daily candles quarantined: {n_q}", f"- B 5m candles quarantined: {n_q5}",
           f"- B observation events quarantined: {len(ev_q)}", "- C records quarantined: 0 (ambiguities annotated in `metadata_annotations.csv`, nothing silently dropped)", "",
           "## Explicit non-repairs",
           "- Quality-case fixture defects are preserved verbatim (they are test inputs).",
           "- Duplicate observation events are preserved (dedupe is consumer behaviour under test).",
           "- Dataset C verification statuses (incl. SOURCE_PENDING) are untouched.",
           "- Daily-bar 00:00Z timestamps retained; completeness is 16:00Z (see rule R7)."]
    (LOGS / "REPAIR_LOG.md").write_text("\n".join(md) + "\n")
    print("prepare done:", json.dumps(ver))
    return 0


if __name__ == "__main__":
    sys.exit(main())
