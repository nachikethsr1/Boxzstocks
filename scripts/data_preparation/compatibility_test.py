#!/usr/bin/env python3
"""Compatibility test: prepared Datasets B/C through existing repo interfaces.

Uses an ISOLATED temporary SQLite DB — the production data/store/*.db files
are never opened for writing. No repo code is modified. Writes
STOCKMIND_DATA_PREPARATION/compatibility_reports/compatibility_report.json.
"""

from __future__ import annotations

import csv
import json
import re
import sqlite3
import sys
import tempfile
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from data.ingestion.candles import parse_historical_csv, resample_candles, validate_candle  # noqa: E402
from data.store import CandleStore  # noqa: E402

PKG_B = REPO / "STOCKMIND_DATA_PREPARATION/original_inventory/extracted/STOCKMIND_V17_DATASETS/DATASET_B_SYNTHETIC"
PREP_B = REPO / "STOCKMIND_DATA_PREPARATION/prepared_dataset_b"
PREP_C = REPO / "STOCKMIND_DATA_PREPARATION/prepared_dataset_c"
OUT = REPO / "STOCKMIND_DATA_PREPARATION/compatibility_reports/compatibility_report.json"


def read_rows(path):
    with open(path, newline="", encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def prepared_candles(fname, tf):
    out = []
    for r in read_rows(PREP_B / fname):
        out.append({"symbol": r["symbol"], "ts": int(r["ts"]), "timeframe": tf,
                    "open": float(r["open"]), "high": float(r["high"]), "low": float(r["low"]),
                    "close": float(r["close"]), "volume": float(r["volume"]),
                    "source": "simulated", "quality": "simulated"})
    return out


def scalars(d, prefix=""):
    out = {}
    for k, v in (d or {}).items():
        if isinstance(v, (int, float, str, bool)) or v is None:
            out[prefix + k] = v
        elif isinstance(v, dict):
            out.update(scalars(v, prefix + k + "."))
    return out


def main():
    R = {}

    # ---- 1. RAW (unmodified) Dataset B through repo parsers/validator ----
    raw_daily = PKG_B / "synthetic_daily_ohlcv.csv"
    raw_row = read_rows(raw_daily)[0]
    raw_candle = {"symbol": raw_row["instrument_id"], "ts": 978307200, "timeframe": "1d",
                  "open": float(raw_row["open"]), "high": float(raw_row["high"]),
                  "low": float(raw_row["low"]), "close": float(raw_row["close"]),
                  "volume": float(raw_row["volume"]), "source": "simulated", "quality": "simulated"}
    R["raw_validate_candle_error"] = validate_candle(raw_candle)
    acc_nodefault, rep_nodefault = parse_historical_csv(str(raw_daily), "1d")
    acc_forced, rep_forced = parse_historical_csv(str(raw_daily), "1d", default_symbol="SYNTEST")
    R["raw_parser_no_default_symbol"] = {"accepted": len(acc_nodefault),
                                         "rejected_sample": rep_nodefault["rejected"][:2]}
    R["raw_parser_forced_symbol"] = {"accepted": len(acc_forced),
                                     "rejected_sample": rep_forced["rejected"][:2],
                                     "out_of_order_rows": rep_forced["out_of_order_rows"],
                                     "quality_forced_by_parser": acc_forced[0]["quality"] if acc_forced else None,
                                     "source_forced_by_parser": acc_forced[0]["source"] if acc_forced else None}

    # ---- 2. Isolated-store ingest of prepared candles ----
    tmpdir = tempfile.mkdtemp(prefix="stockmind_audit_")
    db_path = str(Path(tmpdir) / "compat_test.db")
    store = CandleStore(db_path)
    daily = prepared_candles("candles_1d_prepared.csv", "1d")
    five = prepared_candles("candles_5m_prepared.csv", "5m")
    r_daily = store.add_candles(daily)
    r_five = store.add_candles(five)
    r_daily_again = store.add_candles(daily)
    # conflict probe: same key, valid-but-different close (== open) — first-wins
    probe = dict(daily[0])
    probe["close"] = float(daily[0]["open"])
    r_probe = store.add_candles([probe])
    conn = sqlite3.connect(db_path)
    stored_close = conn.execute("SELECT close FROM candles WHERE symbol=? AND timeframe='1d' AND ts=?",
                                (daily[0]["symbol"], daily[0]["ts"])).fetchone()[0]
    total = conn.execute("SELECT COUNT(*) FROM candles").fetchone()[0]
    per_tf = dict(conn.execute("SELECT timeframe, COUNT(*) FROM candles GROUP BY timeframe").fetchall())
    conn.close()
    R["store_ingest"] = {
        "db_path_isolated": db_path,
        "daily_first_add": {k: r_daily[k] for k in ("accepted", "duplicates_ignored")},
        "daily_rejected": len(r_daily["rejected"]),
        "five_first_add": {k: r_five[k] for k in ("accepted", "duplicates_ignored")},
        "five_rejected": len(r_five["rejected"]),
        "daily_readd_idempotency": {k: r_daily_again[k] for k in ("accepted", "duplicates_ignored")},
        "conflict_probe_flipped_close": {"add_result": {k: r_probe[k] for k in ("accepted", "duplicates_ignored")},
                                         "stored_close_unchanged": stored_close == float(daily[0]["close"]),
                                         "note": "INSERT OR IGNORE: first-wins, conflict silently counted as duplicate (no error surfaced)"},
        "total_rows": total, "rows_by_timeframe": per_tf,
    }

    # ---- 3. Retrieval ----
    syms = store.symbols()
    counts_1d = Counter()
    counts_5m = Counter()
    for s in syms:
        counts_1d[store.bounds(s, "1d")[2]] += 1
        counts_5m[store.bounds(s, "5m")[2]] += 1
    R["retrieval"] = {"symbols": len(syms), "daily_bar_count_distribution": dict(counts_1d),
                      "five_bar_count_distribution": dict(counts_5m),
                      "timeframes_for_sample": store.timeframes_for(syms[0]) if syms else []}

    # ---- 4. Resampling 5m -> 1d (repo requires complete buckets) ----
    sample_sym = syms[0]
    sample_5m = [c for c in five if c["symbol"] == sample_sym]
    bucket_list, bucket_report = resample_candles(sample_5m, "5m", "1d")
    res_to = store.resample_to(sample_sym, "1d")
    R["resample_5m_to_1d"] = {"sample_symbol": sample_sym, "input_5m_bars": len(sample_5m),
                              "complete_daily_buckets": len(bucket_list), "resample_report": bucket_report,
                              "store_resample_to_result": scalars(res_to),
                              "note": "Dataset B 5m covers 3 sessions/scenario; repo resampler emits only complete 288-bar UTC days -> 0 by design. Import daily bars natively."}

    # ---- 5. V1.5 quality evaluator over all prepared daily series ----
    from research_engine.quality import evaluate_candles
    by_sym_daily = {}
    for c in daily:
        by_sym_daily.setdefault(c["symbol"], []).append(c)
    check_status = {}
    jump_warnings = []
    for sym, rows in by_sym_daily.items():
        rep = evaluate_candles(sorted(rows, key=lambda x: x["ts"]), "1d", sym)
        for chk in rep["checks"]:
            check_status.setdefault(chk["check"], Counter())[chk["status"]] += 1
            if chk["check"] == "suspicious_price_jumps" and chk["status"] == "warning":
                jump_warnings.append(sym)
    R["quality_evaluator_daily"] = {k: dict(v) for k, v in sorted(check_status.items())}
    R["quality_evaluator_daily"]["suspicious_jump_warning_symbols"] = jump_warnings

    # ---- 6. V1.6 features + snapshots + condition labels ----
    from decision_engine.conditions import classify_condition
    from decision_engine.snapshots import FeatureSnapshotBuilder
    from research_engine.features import compute_features
    warm_full = 0
    first_warm = Counter()
    labels_119, labels_59, present_counts = Counter(), Counter(), []
    for sym, rows in by_sym_daily.items():
        rows = sorted(rows, key=lambda x: x["ts"])
        payload = compute_features(rows, "1d")
        builder = FeatureSnapshotBuilder(rows, payload, "1d")
        snap119 = builder.build(len(rows) - 1)
        present_counts.append(snap119["present_feature_count"])
        if snap119["warmup_complete"]:
            warm_full += 1
        fw = next((i for i in range(len(rows)) if builder.build(i)["warmup_complete"]), None)
        first_warm[fw] += 1
        labels_119[classify_condition(snap119)["label"]] += 1
        labels_59[classify_condition(builder.build(59))["label"]] += 1
    R["v16_features_daily"] = {"warmup_complete_at_bar119": warm_full, "of_symbols": len(by_sym_daily),
                               "first_warm_bar_index_distribution": {str(k): v for k, v in sorted(first_warm.items(), key=lambda kv: (kv[0] is None, kv[0]))},
                               "present_feature_count_at_119_minmax": [min(present_counts), max(present_counts)],
                               "condition_label_at_59": dict(labels_59), "condition_label_at_119": dict(labels_119)}

    # ---- 7. V1.6 ReplayEngine smoke (in-memory, nothing persisted) ----
    from decision_engine.replay import ReplayEngine
    mapping = {r["symbol_prepared"]: r for r in read_rows(PREP_B / "instrument_mapping_b.csv")}
    inv_map = {r["scenario_id"]: r["symbol_prepared"] for r in read_rows(PREP_B / "instrument_mapping_b.csv")}
    replay_out = {}
    for sid in ("SCN-0001", "SCN-0095", "SCN-0189"):
        sym = inv_map[sid]
        rows = sorted(by_sym_daily[sym], key=lambda x: x["ts"])
        eng = ReplayEngine(rows, "1d")
        res1 = eng.run(sym)
        res2 = ReplayEngine(rows, "1d").run(sym)
        replay_out[sid] = {"symbol": sym, "scalars": scalars(res1),
                           "deterministic_rerun_equal": scalars(res1) == scalars(res2)}
    five_by_sym = {}
    for c in five:
        five_by_sym.setdefault(c["symbol"], []).append(c)
    halt_sid = next(s for s, v in inv_map.items())
    defs = {d["scenario_id"]: d for d in json.loads((PREP_B / "evaluation" / "synthetic_scenario_definitions.json").read_text())["scenarios"]}
    halt_sid = next(sid for sid, d in defs.items() if d["scenario_type"] == "TRADING_HALT")
    hsym = inv_map[halt_sid]
    hrows = sorted(five_by_sym[hsym], key=lambda x: x["ts"])
    hres = ReplayEngine(hrows, "5m").run(hsym)
    replay_out["TRADING_HALT_5m"] = {"scenario": halt_sid, "symbol": hsym, "input_bars": len(hrows), "scalars": scalars(hres)}
    R["v16_replay_smoke"] = replay_out

    # ---- 8. Observation events through V1.6 ObservationProcessor ----
    from decision_engine.observations import ObservationProcessor, make_observation
    events = read_rows(PREP_B / "observation_events_prepared.csv")
    ev_by_sym = {}
    for e in events:
        ev_by_sym.setdefault(e["symbol"], []).append(e)
    type_of_sym = {v: defs[k]["scenario_type"] for k, v in inv_map.items()}
    agg_default, agg_stale30 = {}, {}
    priceless = 0
    dup_evaluated = 0
    for sym, evs in ev_by_sym.items():
        stype = type_of_sym.get(sym, "?")
        if not stype.startswith(("DELAYED", "DUPLICATE", "OUT_OF_ORDER", "STALE", "NEW_TRADE", "QUOTE",
                                 "TRADES_SAME", "BID_", "ASK_", "SPREAD", "MISSING_EVENTS")):
            continue
        for cfgname, cfg, agg in (("default", None, agg_default), ("stale30", {"stale_after_seconds": 30}, agg_stale30)):
            proc = ObservationProcessor("5m", cfg)
            seen_keys = set()
            for idx, e in enumerate(evs):
                if e["last_trade_price"] == "":
                    priceless += 1
                    continue
                obs = make_observation(instrument=sym, source="synthetic_events",
                                       event_ts=int(e["event_ts"]), receive_ts=int(e["receive_ts"]),
                                       price=float(e["last_trade_price"]),
                                       volume=float(e["trade_volume"]) if e["trade_volume"] else None,
                                       bid=float(e["bid_price"]) if e["bid_price"] else None,
                                       ask=float(e["ask_price"]) if e["ask_price"] else None,
                                       quality="simulated", seq=idx)
                out = proc.classify(obs)
                agg.setdefault(stype, Counter())[out["classification"]] += 1
                key = (e["event_ts"], e["last_trade_price"], e["event_type"])
                if key in seen_keys and out.get("evaluate"):
                    dup_evaluated += 1
                seen_keys.add(key)
    R["event_processor"] = {
        "price_less_events_skipped_by_candle_centric_processor": priceless,
        "note": "MARKET_OPEN/CLOSE/HALT/RESUME rows without last_trade_price cannot be fed as price observations; a consumer adapter must handle session events separately.",
        "duplicate_events_classified_evaluating": dup_evaluated,
        "classifications_default_config_by_type": {k: dict(v) for k, v in sorted(agg_default.items())},
        "classifications_stale30_config_by_type": {k: dict(v) for k, v in sorted(agg_stale30.items())},
        "note_stale": "Default stale threshold = 2x5m step = 600s: DELAYED_OBSERVATIONS lags (30-120s) classify as new. stale_after_seconds is consumer-configurable without engine changes.",
    }

    # ---- 9. Dataset C vs repo instruments registry ----
    from research_engine.instruments import build_registry, find_instrument
    registry = build_registry(store)
    c_instruments = read_rows(PREP_C / "instruments.csv")
    repo_sym_re = re.compile(r"^[A-Z][A-Z0-9._\-]{0,11}$")
    R["instruments_dataset_c"] = {
        "repo_registry_size": len(registry),
        "find_NVDA_bare": (find_instrument(registry, "NVDA") or {}).get("internal_id"),
        "find_EQ_XNAS_NVDA_datasetc_id": find_instrument(registry, "EQ:XNAS:NVDA"),
        "dataset_c_symbols_passing_repo_regex": sum(1 for r in c_instruments if repo_sym_re.match(r["symbol"])),
        "dataset_c_instruments": len(c_instruments),
        "note": "Repo registry is keyed by internal catalogue ids (SYNTH_*/bare tickers) built from data/assets/catalog.json; Dataset C qualified ids (EQ:XNAS:NVDA) need an adapter mapping (exchange_code,symbol)->internal_id. No such loader exists today; Dataset C fields map cleanly (symbol/exchange/currency verified in audit).",
    }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(R, indent=1, default=str) + "\n")
    print("compat written:", OUT)
    print("raw validate error:", R["raw_validate_candle_error"])
    print("parser forced-symbol accepted:", R["raw_parser_forced_symbol"]["accepted"], "quality:", R["raw_parser_forced_symbol"]["quality_forced_by_parser"])
    print("store ingest:", R["store_ingest"]["daily_first_add"], R["store_ingest"]["five_first_add"], "readd:", R["store_ingest"]["daily_readd_idempotency"], "total:", R["store_ingest"]["total_rows"])
    print("resample buckets:", R["resample_5m_to_1d"]["complete_daily_buckets"])
    print("v16 warm@119:", R["v16_features_daily"]["warmup_complete_at_bar119"], "/", R["v16_features_daily"]["of_symbols"], "first-warm:", R["v16_features_daily"]["first_warm_bar_index_distribution"])
    print("labels@119:", dict(R["v16_features_daily"]["condition_label_at_119"]))
    print("replay deterministic:", {k: v.get("deterministic_rerun_equal") for k, v in R["v16_replay_smoke"].items()})
    print("event priceless skipped:", priceless, "dup evaluated:", dup_evaluated)
    print("registry:", R["instruments_dataset_c"]["repo_registry_size"], "find NVDA:", R["instruments_dataset_c"]["find_NVDA_bare"], "find EQ:XNAS:NVDA:", R["instruments_dataset_c"]["find_EQ_XNAS_NVDA_datasetc_id"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
