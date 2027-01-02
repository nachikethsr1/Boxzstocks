#!/usr/bin/env python3
"""Independent audit of STOCKMIND V1.7 Datasets B and C (extracted from Drive ZIP).

Reimplements the package validators' checks from the data-files alone, plus
STOCKMIND-repository readiness extras (symbol pattern, grid alignment, enum
mappings, partial dates, missing exchange references). Writes JSON findings
to STOCKMIND_DATA_PREPARATION/validation_reports/. Does NOT trust the
package's own validation_report.json / verification_report.json — those are
cross-checked at the end.

Usage: python3 scripts/data_preparation/audit_datasets.py
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import math
import re
import statistics as st
import sys
from collections import Counter, defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PKG = REPO / "STOCKMIND_DATA_PREPARATION/original_inventory/extracted/STOCKMIND_V17_DATASETS"
OUT = REPO / "STOCKMIND_DATA_PREPARATION/validation_reports"
B = PKG / "DATASET_B_SYNTHETIC"
C = PKG / "DATASET_C_INSTRUMENT_INTELLIGENCE"
UTC = dt.timezone.utc

results_b: list[dict] = []
results_c: list[dict] = []


def check(bucket, name, failures, total):
    bucket.append({
        "check": name,
        "items_checked": int(total),
        "failures": len(failures),
        "passed": not failures,
        "examples": [str(x)[:220] for x in list(failures)[:5]],
    })


def rows(path):
    with open(path, newline="", encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def parse_ts(s):
    return dt.datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=UTC)


def parses(s):
    try:
        parse_ts(s)
        return True
    except (ValueError, TypeError):
        return False


# ---------------------------------------------------------------- Dataset B
def audit_b():
    expected_cols = {
        "synthetic_daily_ohlcv.csv": ["instrument_id", "timestamp", "open", "high", "low", "close", "volume", "timeframe", "scenario_id", "market_regime", "data_source", "synthetic_flag"],
        "synthetic_5m_ohlcv.csv": ["instrument_id", "timestamp", "open", "high", "low", "close", "volume", "timeframe", "scenario_id", "market_regime", "data_source", "synthetic_flag"],
        "synthetic_observation_events.csv": ["event_id", "instrument_id", "event_timestamp", "receive_timestamp", "event_type", "last_trade_price", "bid_price", "ask_price", "trade_volume", "spread", "scenario_id", "data_quality", "synthetic_flag"],
        "synthetic_market_regimes.csv": ["scenario_id", "instrument_id", "start_timestamp", "end_timestamp", "regime_label", "volatility_label", "trend_label", "synthetic_flag"],
        "synthetic_corporate_events.csv": ["event_id", "instrument_id", "event_type", "event_timestamp", "description", "simulated_adjustment", "scenario_id", "synthetic_flag"],
        "synthetic_data_quality_cases.csv": ["case_id", "issue_type", "instrument_id", "timestamp", "expected_validation_result", "description", "scenario_id", "synthetic_flag", "open", "high", "low", "close", "volume", "timeframe", "injection_action"],
    }
    data = {f: rows(B / f) for f in expected_cols}
    defs_list = json.loads((B / "synthetic_scenario_definitions.json").read_text())["scenarios"]
    defs = {d["scenario_id"]: d for d in defs_list}
    beh = json.loads((B / "synthetic_expected_behaviour.json").read_text())["scenarios"]
    man = json.loads((B / "synthetic_generation_manifest.json").read_text())

    for f, cols in expected_cols.items():
        head = list(data[f][0].keys()) if data[f] else []
        check(results_b, f"schema.columns_exact:{f}", [c for c in cols if c not in head] + [c for c in head if c not in cols], len(cols))
        check(results_b, f"synthetic_flag_true:{f}", [r for r in data[f] if r["synthetic_flag"] != "true"], len(data[f]))
        check(results_b, f"scenario_ids_resolve:{f}", [r["scenario_id"] for r in data[f] if r["scenario_id"] not in defs], len(data[f]))
        if f != "synthetic_data_quality_cases.csv":
            check(results_b, f"instrument_matches_scenario:{f}",
                  [r["scenario_id"] for r in data[f] if r["instrument_id"] != defs[r["scenario_id"]]["instrument_id"]], len(data[f]))

    check(results_b, "definitions.count_189", [] if len(defs_list) == 189 else [len(defs_list)], 189)
    check(results_b, "definitions.types_63", [] if len({d["scenario_type"] for d in defs_list}) == 63 else [len({d["scenario_type"] for d in defs_list})], 63)
    check(results_b, "definitions.categories_7", [] if len({d["category"] for d in defs_list}) == 7 else [d["category"] for d in defs_list if not str(d["category"]).startswith(tuple("ABCDEFG"))], len(defs_list))
    check(results_b, "definitions.instruments_f0001_f0189",
          [i for i in range(1, 190) if f"SYN:XSYN:F{i:04d}" not in {d["instrument_id"] for d in defs_list}], 189)
    check(results_b, "definitions.seeds_match_manifest",
          [d["scenario_id"] for d in defs_list if man["random_seeds"].get(d["scenario_id"]) != d["random_seed"]], len(defs_list))
    check(results_b, "definitions.scenario_instrument_bijection",
          [k for k, v in Counter(d["instrument_id"] for d in defs_list).items() if v > 1], len(defs_list))
    req_fields = ["scenario_id", "category", "description", "instrument_id", "parameters", "difficulty", "random_seed", "known_limitations", "data_quality_label", "market_regime_labels", "expected_behaviour", "validation_criteria", "objective", "scenario_type", "variant", "synthetic_flag"]
    check(results_b, "definitions.required_fields", [(s, k) for s, d in defs.items() for k in req_fields if k not in d], len(defs) * len(req_fields))
    check(results_b, "expected_behaviour.covers_all", sorted(set(defs) ^ set(beh)), len(defs))
    universal_bad = [sid for sid, e in beh.items()
                     if e.get("must_not") != ["PRESCRIBE_OR_SCORE_A_PROFITABLE_DECISION", "TREAT_AS_REAL_MARKET_DATA"]
                     or "DETERMINISTIC_REPLAY" not in e.get("must", []) or "NO_LOOKAHEAD" not in e.get("must", [])]
    check(results_b, "expected_behaviour.universal_codes", universal_bad, len(beh))

    daily: dict[str, list] = defaultdict(list)
    five: dict[str, list] = defaultdict(list)
    for fname, store, tf in [("synthetic_daily_ohlcv.csv", daily, "1d"), ("synthetic_5m_ohlcv.csv", five, "5m")]:
        bad_ts, bad_ohlc, bad_vol, bad_vol_type, keys, dups, bad_tf, order, grid = [], [], [], [], set(), [], [], [], []
        last: dict[str, dt.datetime] = {}
        for r in data[fname]:
            if not parses(r["timestamp"]):
                bad_ts.append(r["timestamp"])
                continue
            t = parse_ts(r["timestamp"])
            try:
                o, h, l, c = (float(r[k]) for k in ("open", "high", "low", "close"))
                v_raw = r["volume"]
                v = int(v_raw)
                if str(v) != v_raw.strip():
                    bad_vol_type.append((r["instrument_id"], v_raw))
            except (TypeError, ValueError):
                bad_ohlc.append(r["timestamp"])
                continue
            if not (all(math.isfinite(x) and x > 0 for x in (o, h, l, c)) and h >= max(o, c) and l <= min(o, c) and h >= l):
                bad_ohlc.append((r["instrument_id"], r["timestamp"]))
            if v < 0:
                bad_vol.append((r["instrument_id"], r["timestamp"], v))
            k = (r["instrument_id"], r["timeframe"], t)
            if k in keys:
                dups.append(k)
            keys.add(k)
            if r["timeframe"] != tf:
                bad_tf.append(k)
            if r["instrument_id"] in last and t <= last[r["instrument_id"]]:
                order.append(k)
            last[r["instrument_id"]] = t
            off_grid = t.weekday() > 4 or (tf == "5m" and not (10 <= t.hour < 16 and t.minute % 5 == 0 and t.second == 0 and t.microsecond == 0)) or (tf == "1d" and t.time() != dt.time(0, 0))
            if off_grid:
                grid.append(k)
            store[r["scenario_id"]].append((t, o, h, l, c, v))
        for nm, x in [("timestamps_parse", bad_ts), ("ohlc_valid", bad_ohlc), ("volume_non_negative", bad_vol),
                      ("volume_integer_format", bad_vol_type), ("duplicate_keys", dups), ("timeframe_consistent", bad_tf),
                      ("chronological_in_file", order), ("session_grid", grid)]:
            check(results_b, f"{nm}:{tf}", x, len(data[fname]))

    cnt_daily = [sid for sid in defs if len(daily[sid]) != 120]
    check(results_b, "daily.120_sessions_per_scenario", cnt_daily, len(defs))
    agg_fail, agg_cnt = [], 0
    days_per_5m: dict[str, Counter] = {}
    for sid, bars in five.items():
        by_day: dict[dt.date, list] = defaultdict(list)
        for b in bars:
            by_day[b[0].date()].append(b)
        days_per_5m[sid] = Counter({d: len(v) for d, v in by_day.items()})
        dd = {x[0].date(): x for x in daily[sid]}
        for day, bs in by_day.items():
            agg_cnt += 1
            agg = (bs[0][1], max(b[2] for b in bs), min(b[3] for b in bs), bs[-1][4], sum(b[5] for b in bs))
            if day not in dd or agg != dd[day][1:]:
                agg_fail.append((sid, str(day)))
    check(results_b, "five_minute_aggregates_to_daily_exact", agg_fail, agg_cnt)
    halt_sids = {d["scenario_id"] for d in defs_list if d["scenario_type"] == "TRADING_HALT"}
    five_counts_bad = []
    for sid, counts in days_per_5m.items():
        focus_date = None
        d = defs[sid]
        focus_idx = d["parameters"]["focus_session_index"]
        focus_date = sorted(x[0].date() for x in daily[sid])[focus_idx]
        expected_days = {sorted(x[0].date() for x in daily[sid])[focus_idx + off] for off in (-1, 0, 1)}
        if set(counts) != expected_days:
            five_counts_bad.append((sid, "day_set_mismatch"))
            continue
        for day, n in counts.items():
            want = 47 if (sid in halt_sids and day == focus_date) else 72
            if n != want:
                five_counts_bad.append((sid, str(day), n, want))
    check(results_b, "five_minute.72_per_day_except_halt47", five_counts_bad, sum(len(c) for c in days_per_5m.values()))

    # regimes vs definitions segments
    reg_rows = data["synthetic_market_regimes.csv"]
    reg_bad = []
    reg_by_sid: dict[str, list] = defaultdict(list)
    for r in reg_rows:
        reg_by_sid[r["scenario_id"]].append(r)
    for sid, d in defs.items():
        segs = [(0, 60, "BASELINE")] + [(s["start_index"], s["end_index_exclusive"], s["regime"]) for s in d["parameters"]["segments"]]
        got_rows = sorted(reg_by_sid[sid], key=lambda r: r["start_timestamp"])
        if len(got_rows) != len(segs):
            reg_bad.append((sid, "row_count_mismatch", len(got_rows), len(segs)))
            continue
        dates_sorted = sorted(x[0] for x in daily[sid])
        for r, (a, b, lab) in zip(got_rows, segs):
            if r["regime_label"] != lab or parse_ts(r["start_timestamp"]) != dates_sorted[a] or parse_ts(r["end_timestamp"]) != dates_sorted[b - 1]:
                reg_bad.append((sid, lab, r["regime_label"], r["start_timestamp"], str(dates_sorted[a].date())))
    check(results_b, "regimes.match_definition_segments", reg_bad, len(reg_rows))

    # observation events
    events: dict[str, list] = defaultdict(list)
    for r in data["synthetic_observation_events.csv"]:
        events[r["scenario_id"]].append(r)
    causal, arrival, uniq, spread_bad, lab_bad, cnt_ev = [], [], [], [], [], 0
    stale_lab_bad, dup_lab_bad, ooo_lab_bad = [], [], []
    for sid, ev in events.items():
        seen = {}
        prev_rcv = None
        hi = None
        for e in ev:
            cnt_ev += 1
            t, rcv = parse_ts(e["event_timestamp"]), parse_ts(e["receive_timestamp"])
            if rcv < t:
                causal.append(e["event_id"])
            if prev_rcv and rcv < prev_rcv:
                arrival.append(e["event_id"])
            prev_rcv = rcv
            if e["event_id"] in seen and e["data_quality"] != "DUPLICATE":
                uniq.append(e["event_id"])
            seen[e["event_id"]] = e
            if e["bid_price"]:
                b_, a_ = float(e["bid_price"]), float(e["ask_price"])
                if not (a_ > b_ > 0 and abs((a_ - b_) - float(e["spread"])) < 0.005):
                    spread_bad.append(e["event_id"])
            lag = (rcv - t).total_seconds()
            q = e["data_quality"]
            if q == "DELAYED" and lag <= 10:
                lab_bad.append(e["event_id"])
            if q == "OK" and lag >= 1:
                lab_bad.append((e["event_id"], lag))
            if q == "STALE" and lag < 3600:
                stale_lab_bad.append((e["event_id"], lag))
            if q == "DUPLICATE" and e["event_id"] not in seen:
                dup_lab_bad.append(e["event_id"])
            if q == "OUT_OF_ORDER" and not (hi is not None and t < hi):
                ooo_lab_bad.append(e["event_id"])
            hi = t if hi is None else max(hi, t)
    check(results_b, "events.receive_not_before_event", causal, cnt_ev)
    check(results_b, "events.file_in_receive_order", arrival, cnt_ev)
    check(results_b, "events.id_unique_except_duplicate_label", uniq, cnt_ev)
    check(results_b, "events.bid_ask_spread_consistent", spread_bad, cnt_ev)
    check(results_b, "events.delay_labels_consistent", lab_bad, cnt_ev)
    check(results_b, "events.stale_label_lag_ge_3600s", stale_lab_bad, cnt_ev)
    check(results_b, "events.duplicate_label_shares_id", dup_lab_bad, cnt_ev)
    check(results_b, "events.out_of_order_label_actually_late", ooo_lab_bad, cnt_ev)
    check(results_b, "events.scenarios_with_events_42", [] if len(events) == 42 else [len(events)], 42)

    # corporate events (fictional)
    corp = data["synthetic_corporate_events.csv"]
    corp_bad = [r["event_id"] for r in corp if "simulated" not in r["description"]]
    check(results_b, "corporate_events.fictional_label_present", corp_bad, len(corp))
    check(results_b, "corporate_events.timestamps_parse", [r["event_id"] for r in corp if not parses(r["event_timestamp"])], len(corp))

    # quality cases: reference-classifier agreement (spec-reimplementation)
    known = {d["instrument_id"] for d in defs_list}
    stored5 = {}
    for r in data["synthetic_5m_ohlcv.csv"]:
        stored5[(r["instrument_id"], parse_ts(r["timestamp"]))] = tuple(r[k] for k in ("open", "high", "low", "close", "volume"))

    def classify(q):
        if q["injection_action"] == "REMOVE":
            return "FLAG_GAP" if (q["instrument_id"], parse_ts(q["timestamp"])) in stored5 else "TARGET_NOT_FOUND"
        if q["instrument_id"] not in known or q["timeframe"] != "5m":
            return "REJECT"
        try:
            t = dt.datetime.fromisoformat(q["timestamp"].replace("Z", "+00:00"))
        except ValueError:
            return "REJECT"
        if t.tzinfo is None or t.year > 2050 or t.minute % 5 or t.second:
            return "REJECT"
        try:
            o, h, l, c = (float(q[k]) for k in ("open", "high", "low", "close"))
            v = int(q["volume"])
        except (TypeError, ValueError):
            return "REJECT"
        if v < 0 or h < max(o, c) or l > min(o, c) or h < l:
            return "REJECT"
        if t.utcoffset() != dt.timedelta(0):
            return "NORMALISE_THEN_DEDUPLICATE" if (q["instrument_id"], t.astimezone(UTC)) in stored5 else "UNMATCHED_OFFSET"
        if v == 0:
            return "ACCEPT_WITH_FLAG"
        if stored5.get((q["instrument_id"], t)) == tuple(q[k] for k in ("open", "high", "low", "close", "volume")):
            return "SKIP_OR_REJECT_DUPLICATE"
        return "ACCEPT"

    qcases = data["synthetic_data_quality_cases.csv"]
    check(results_b, "quality_cases.reference_classifier_agrees",
          [(x["case_id"], x["expected_validation_result"], classify(x)) for x in qcases if classify(x) != x["expected_validation_result"]], len(qcases))
    check(results_b, "quality_cases.six_per_f_scenario",
          [sid for sid in defs if defs[sid]["category"] == "F_DATA_QUALITY" and sum(1 for x in qcases if x["scenario_id"] == sid) != 6],
          sum(1 for d in defs.values() if d["category"] == "F_DATA_QUALITY"))
    valid_keys = {(r["instrument_id"], r["timestamp"], r["open"], r["high"], r["low"], r["close"], r["volume"], r["timeframe"])
                  for f in ("synthetic_5m_ohlcv.csv", "synthetic_daily_ohlcv.csv") for r in data[f]}
    rej = [x for x in qcases if x["expected_validation_result"] == "REJECT"]
    check(results_b, "quality_cases.invalid_rows_isolated_from_clean",
          [x["case_id"] for x in rej if tuple(x[k] for k in ("instrument_id", "timestamp", "open", "high", "low", "close", "volume", "timeframe")) in valid_keys], len(rej))

    # manifest integrity
    check(results_b, "manifest.file_sha256_match",
          [f for f, h in man["file_sha256"].items() if hashlib.sha256((B / f).read_bytes()).hexdigest() != h], len(man["file_sha256"]))
    check(results_b, "manifest.row_counts_match",
          [f for f, n in man["row_counts"].items() if len(data[f]) != n], len(man["row_counts"]))
    allow = set(man["model_input_columns"]["ohlcv"]) | set(man["model_input_columns"]["events"])
    check(results_b, "manifest.label_columns_excluded_from_model_inputs", sorted(allow & set(man["evaluation_only_columns"])), len(allow))

    # criteria (spec formulas, independently implemented)
    def metric(sid, m, a):
        d = daily[sid]
        o = [x[1] for x in d]; c = [x[4] for x in d]; v = [x[5] for x in d]
        r = [0.0] + [math.log(c[i] / c[i - 1]) for i in range(1, len(c))]
        gap = [0.0] + [math.log(o[i] / c[i - 1]) for i in range(1, len(c))]
        sd = lambda x, y: st.pstdev(r[x:y])
        net = lambda x, y: math.log(c[y - 1] / c[x - 1])
        if m == "net": return net(a["a"], a["b"])
        if m == "abs_net": return abs(net(a["a"], a["b"]))
        if m == "std": return sd(a["a"], a["b"])
        if m == "std_ratio": return sd(a["a"], a["b"]) / sd(a["c"], a["d"])
        if m == "block_std_increasing":
            x = [sd(i, i + a["k"]) for i in range(a["a"], a["b"], a["k"])]
            return int(all(q > p for p, q in zip(x, x[1:])))
        if m == "efficiency": return abs(sum(r[a["a"]:a["b"]])) / sum(map(abs, r[a["a"]:a["b"]]))
        if m == "max_close_over_range": return max(c[a["c"]:a["d"]]) / max(c[a["a"]:a["b"]]) - 1
        if m == "min_close_under_range": return min(c[a["c"]:a["d"]]) / min(c[a["a"]:a["b"]]) - 1
        if m == "last_vs_range_high": return c[-1] / max(c[a["a"]:a["b"]]) - 1
        if m == "last_vs_range_low": return c[-1] / min(c[a["a"]:a["b"]]) - 1
        if m == "gap_count": return sum(abs(g) > a["threshold"] for g in gap[a["a"]:a["b"]])
        if m == "direction_changes": return sum(r[i] * r[i - 1] < 0 for i in range(a["a"] + 1, a["b"]))
        if m == "unique_closes": return len(set(c[a["a"]:a["b"]]))
        if m == "flat_bars": return sum(d[i][1] == d[i][2] == d[i][3] == d[i][4] for i in range(a["a"], a["b"]))
        if m == "max_over_median_abs":
            x = [abs(q) for q in r[a["a"]:a["b"]]]
            return max(x) / st.median(x)
        if m == "vol_ratio": return st.mean(v[a["a"]:a["b"]]) / st.mean(v[a["c"]:a["d"]])
        if m == "return_at": return r[a["i"]]
        if m == "volume_at_ratio": return v[a["i"]] / st.mean(v[:60])
        if m == "gap_at": return gap[a["i"]]
        if m == "abs_gap_at": return abs(gap[a["i"]])
        if m == "missing_5m_bars":
            day = d[a["i"]][0].date()
            return 72 - sum(b[0].date() == day for b in five[sid])
        if m == "weekday_holes":
            have = {x[0].date() for x in d}; day = d[0][0].date(); n = 0
            while day < d[-1][0].date():
                n += day.weekday() < 5 and day not in have
                day += dt.timedelta(1)
            return n
        if m == "quality_cases": return sum(q["scenario_id"] == sid for q in qcases)
        ev = events[sid]
        if m == "ev_trades": return sum(e["event_type"] == "TRADE" for e in ev)
        if m in ("ev_quote_only_run", "ev_same_price_run"):
            best = run = 0; prev = None
            for e in ev:
                if m == "ev_quote_only_run":
                    run = run + 1 if e["event_type"] == "QUOTE" else 0
                elif e["event_type"] == "TRADE":
                    run = run + 1 if e["last_trade_price"] == prev else 1
                    prev = e["last_trade_price"]
                best = max(best, run)
            return best
        if m == "ev_one_sided_moves":
            q = [e for e in ev if e["event_type"] == "QUOTE"]
            mv, fx = ("bid_price", "ask_price") if a["side"] == "bid" else ("ask_price", "bid_price")
            return sum(x[mv] != y[mv] and x[fx] == y[fx] for x, y in zip(q, q[1:]))
        if m == "ev_spread_ratio":
            q = [(parse_ts(e["event_timestamp"]), float(e["spread"])) for e in ev if e["event_type"] == "QUOTE"]
            cut = q[0][0].replace(hour=13, minute=0, second=0, microsecond=0)
            return st.mean(x for t, x in q if t >= cut) / st.mean(x for t, x in q if t < cut)
        if m == "ev_delayed":
            return sum((parse_ts(e["receive_timestamp"]) - parse_ts(e["event_timestamp"])).total_seconds() > a["seconds"] for e in ev)
        if m == "ev_out_of_order":
            hi = None; n = 0
            for e in ev:
                t = parse_ts(e["event_timestamp"])
                n += hi is not None and t < hi
                hi = t if hi is None else max(hi, t)
            return n
        if m == "ev_duplicates": return len(ev) - len({e["event_id"] for e in ev})
        if m == "ev_missing_seq":
            ids = {int(e["event_id"].rsplit("-", 1)[1]) for e in ev}
            return max(ids) - len(ids)
        if m == "ev_max_receive_gap_s":
            return max((parse_ts(y["receive_timestamp"]) - parse_ts(x["receive_timestamp"])).total_seconds() for x, y in zip(ev, ev[1:]))
        if m == "ev_outside_session":
            return sum(not (10 <= parse_ts(e["event_timestamp"]).hour < 16 or parse_ts(e["event_timestamp"]).strftime("%H%M") == "1600") for e in ev)
        raise KeyError(m)

    ops = {">=": lambda x, y: x >= y, "<=": lambda x, y: x <= y, "==": lambda x, y: x == y}
    crit_fail, crit_cnt = [], 0
    for sid, d in defs.items():
        for c in d["validation_criteria"]:
            crit_cnt += 1
            val = metric(sid, c["metric"], c["args"])
            if not ops[c["op"]](val, c["value"]):
                crit_fail.append((sid, d["scenario_type"], c["metric"], round(float(val), 5), c["op"], c["value"]))
    check(results_b, "criteria.all_255_evaluated", crit_fail, crit_cnt)

    # repo-readiness extras
    sym_re = re.compile(r"^[A-Z][A-Z0-9._\-]{0,11}$")
    raw_ids = {d["instrument_id"] for d in defs_list}
    check(results_b, "repo.symbol_pattern_raw_ids_fail", [i for i in raw_ids if not sym_re.match(i)], len(raw_ids))
    check(results_b, "repo.data_source_values",
          [v for v in {r["data_source"] for r in data["synthetic_daily_ohlcv.csv"]} if v != "SYNTHETIC_STOCKMIND_GEN_1"],
          len({r["data_source"] for r in data["synthetic_daily_ohlcv.csv"]}))
    misalign = []
    for tf, store in (("5m", five), ("1d", daily)):
        step = 300 if tf == "5m" else 86400
        for sid, bars in store.items():
            for b in bars:
                if int(b[0].timestamp()) % step != 0:
                    misalign.append((sid, str(b[0])))
                    break
    check(results_b, "repo.epoch_grid_alignment_after_conversion", misalign, len(defs) * 2)

    pkg_report = json.loads((B / "validation_report.json").read_text()) if (B / "validation_report.json").exists() else {}
    return {
        "dataset": "B", "checks_total": len(results_b),
        "checks_passed": sum(r["passed"] for r in results_b),
        "passed": all(r["passed"] for r in results_b),
        "package_report_claims": {"checks_total": pkg_report.get("checks_total"), "checks_passed": pkg_report.get("checks_passed"), "passed": pkg_report.get("passed")},
        "checks": results_b,
    }


# ---------------------------------------------------------------- Dataset C
def isin_ok(s):
    if not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]", s):
        return False
    d = "".join(str(int(c, 36)) for c in s)
    t = 0
    for i, ch in enumerate(reversed(d)):
        n = int(ch) * (2 if i % 2 else 1)
        t += n // 10 + n % 10
    return t % 10 == 0


def audit_c():
    I = rows(C / "instruments.csv"); Co = rows(C / "companies.csv"); X = rows(C / "exchanges.csv")
    E = rows(C / "corporate_events.csv"); T = rows(C / "trading_calendars.csv"); S = rows(C / "data_sources.csv")
    tables = {"instruments": I, "companies": Co, "exchanges": X, "corporate_events": E, "trading_calendars": T, "data_sources": S}
    need = {
        "instruments": "instrument_id,symbol,company_name,exchange_code,exchange_name,country,currency,asset_type,sector,industry,isin_if_applicable,listing_status,primary_source_url,secondary_source_url,verification_status,last_verified_at",
        "companies": "company_id,legal_company_name,common_name,country,headquarters_country,sector,industry,official_website,investor_relations_url,official_source_url,verification_status,last_verified_at",
        "exchanges": "exchange_code,exchange_name,country,currency,IANA_timezone,trading_calendar_source,official_website,verification_status",
        "corporate_events": "event_id,instrument_id,company_id,event_type,announcement_date,effective_date,event_description,official_source_url,verification_status,last_verified_at",
        "trading_calendars": "exchange_code,session_date,session_status,market_open_local,market_close_local,timezone,holiday_name,official_source_url,verification_status",
        "data_sources": "source_id,provider_name,source_type,official_url,coverage,geographic_scope,data_categories,access_date,licensing_notes,commercial_use_status,verification_status",
    }
    for n, rs in tables.items():
        check(results_c, f"required_columns:{n}", [c for c in need[n].split(",") if c not in rs[0]], len(need[n].split(",")))
        check(results_c, f"status_values:{n}", [r for r in rs if r["verification_status"] not in ("VERIFIED_METADATA", "SOURCE_PENDING", "UNVERIFIED")], len(rs))
    check(results_c, "status.unverified_never_used", [n for n, rs in tables.items() for r in rs if r["verification_status"] == "UNVERIFIED"], sum(len(x) for x in tables.values()))

    def uniq(name, rs, key):
        check(results_c, f"unique:{name}", [k for k, v in Counter(tuple(r[x] for x in key) for r in rs).items() if v > 1], len(rs))

    uniq("instrument_id", I, ["instrument_id"]); uniq("exchange_symbol", I, ["exchange_code", "symbol"])
    uniq("company_id", Co, ["company_id"]); uniq("exchange_code", X, ["exchange_code"])
    uniq("event_id", E, ["event_id"]); uniq("event_content", E, ["instrument_id", "event_type", "announcement_date"])
    uniq("calendar_day", T, ["exchange_code", "session_date"]); uniq("source_id", S, ["source_id"])

    check(results_c, "instrument_id_qualified_and_symbol_suffix",
          [r["instrument_id"] for r in I if not re.fullmatch(r"(EQ|IDX):[A-Z]+:[A-Z0-9.]+", r["instrument_id"]) or not r["instrument_id"].endswith(":" + r["symbol"])], len(I))
    check(results_c, "asset_types_match_prefix",
          [r["instrument_id"] for r in I if r["asset_type"] not in ("EQUITY", "INDEX") or r["asset_type"] != ("EQUITY" if r["instrument_id"].startswith("EQ:") else "INDEX")], len(I))
    check(results_c, "currency_codes", [r.get("instrument_id", r.get("exchange_code")) for r in I + X if r["currency"] not in ("USD", "INR")], len(I + X))
    codes = {r["exchange_code"] for r in X}
    ids = {r["instrument_id"]: r for r in I}
    cids = {r["company_id"] for r in Co}
    check(results_c, "instrument_exchange_refs",
          [r["instrument_id"] for r in I if r["exchange_code"] not in codes and not (r["asset_type"] == "INDEX" and not r["exchange_code"])], len(I))
    check(results_c, "instrument_exchange_prefix_coverage",
          [f"{r['instrument_id']} -> {r['exchange_code']!r} (no exchanges.csv row)" for r in I if r["exchange_code"] and r["exchange_code"] not in codes], len(I))
    check(results_c, "equity_company_refs", [r["instrument_id"] for r in I if r["asset_type"] == "EQUITY" and r["company_id"] not in cids], len(I))
    check(results_c, "index_company_refs_documented",
          [r["instrument_id"] for r in I if r["asset_type"] == "INDEX" and r["company_id"]], len(I))
    isins = [r for r in I if r["isin_if_applicable"]]
    check(results_c, "isin_check_digits", [r["isin_if_applicable"] for r in isins if not isin_ok(r["isin_if_applicable"])], len(isins))
    for n, rs, u in [("instruments", I, "primary_source_url"), ("companies", Co, "official_source_url"),
                     ("corporate_events", E, "official_source_url"), ("trading_calendars", T, "official_source_url"),
                     ("data_sources", S, "official_url")]:
        v = [r for r in rs if r["verification_status"] == "VERIFIED_METADATA"]
        check(results_c, f"verified_has_source_url:{n}", [r.get("instrument_id", r.get("company_id", r.get("event_id", r.get("exchange_code", r.get("source_id"))))) for r in v if not r[u].startswith("https://")], len(v))
        if "last_verified_at" in rs[0]:
            check(results_c, f"verified_has_date:{n}", [r.get("instrument_id", "") for r in v if not r["last_verified_at"]], len(v))
    check(results_c, "pending_fields_blank_or_pending_on_verified",
          [(r["instrument_id"], f) for r in I if r["verification_status"] == "VERIFIED_METADATA" for f in r["pending_fields"].split(";") if f and r.get(f)], len(I))
    check(results_c, "event_refs_instrument_company_consistent",
          [r["event_id"] for r in E if r["instrument_id"] not in ids or ids[r["instrument_id"]]["company_id"] != r["company_id"]], len(E))

    def dparse(s):
        try:
            return dt.date.fromisoformat(s)
        except ValueError:
            return None

    check(results_c, "event_dates_parse",
          [r["event_id"] for r in E for f in ("announcement_date", "effective_date", "record_date", "payment_date") if r[f] and not dparse(r[f])], len(E))
    check(results_c, "event_date_order_effective_ge_announcement",
          [r["event_id"] for r in E if r["effective_date"] and dparse(r["effective_date"]) and dparse(r["announcement_date"]) and dparse(r["effective_date"]) < dparse(r["announcement_date"])], len(E))
    check(results_c, "calendar_exchange_refs", [r["exchange_code"] for r in T if r["exchange_code"] not in codes], len(T))
    check(results_c, "calendar_365_rows_per_exchange", [c for c in codes if sum(r["exchange_code"] == c for r in T) != 365], len(codes))
    all_dates = {dt.date(2027, 1, 1) + dt.timedelta(days=i) for i in range(365)}
    check(results_c, "calendar.covers_all_2027_dates",
          [c for c in codes if {dparse(r["session_date"]) for r in T if r["exchange_code"] == c} != all_dates], len(codes))
    bad_cal = []
    for r in T:
        d = dparse(r["session_date"])
        op = r["session_status"] in ("SCHEDULED_OPEN", "EARLY_CLOSE")
        w = d.weekday() > 4 if d else True
        if op != bool(r["market_open_local"] and r["market_close_local"]) or (op and w) or (r["session_status"] == "WEEKEND" and not w):
            bad_cal.append((r["exchange_code"], r["session_date"], r["session_status"]))
        if r["session_status"] == "HOLIDAY" and r["market_open_local"]:
            bad_cal.append((r["exchange_code"], r["session_date"], "holiday_with_times"))
    check(results_c, "calendar_status_consistency", bad_cal, len(T))
    sig = lambda c: [(r["session_date"], r["session_status"], r["market_close_local"]) for r in T if r["exchange_code"] == c]
    check(results_c, "calendars.NSE_BSE_agree", [] if sig("XNSE") == sig("XBOM") else ["differ"], 365)
    check(results_c, "calendars.NYSE_NASDAQ_agree", [] if sig("XNYS") == sig("XNAS") else ["differ"], 365)
    tzmap = {r["exchange_code"]: r["IANA_timezone"] for r in X}
    check(results_c, "calendar.timezone_matches_exchange",
          [(r["exchange_code"], r["timezone"]) for r in T if tzmap.get(r["exchange_code"]) != r["timezone"]], len(T))
    check(results_c, "calendar.weekday_holidays_have_names",
          [(r["exchange_code"], r["session_date"]) for r in T if r["session_status"] in ("HOLIDAY", "EARLY_CLOSE") and not r["holiday_name"] and r["session_status"] == "HOLIDAY"], len(T))
    check(results_c, "sources.commercial_use_never_cleared",
          [r["source_id"] for r in S if r["commercial_use_status"] not in ("REVIEW_REQUIRED", "LICENCE_REQUIRED_FOR_INDEX_DATA")], len(S))
    partial_dates = [r["instrument_id"] for r in I if r["source_document_date"] and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", r["source_document_date"])]
    check(results_c, "instruments.source_document_date_full_iso", partial_dates, len(I))
    man_c = json.loads((PKG / "validation/source_manifest_c.json").read_text())
    check(results_c, "source_manifest.entries_73", [] if len(man_c) == 73 else [len(man_c)], 73)
    man_keys = {(m["record_type"], m["record_id"]) for m in man_c}
    need_keys = ({("instrument", r["instrument_id"]) for r in I} | {("company", r["company_id"]) for r in Co}
                 | {("corporate_event", r["event_id"]) for r in E})
    check(results_c, "source_manifest.covers_instruments_companies_events", sorted(need_keys - man_keys), len(need_keys))
    pending = {n: [r.get("instrument_id", r.get("company_id", r.get("event_id", r.get("source_id", "?")))) for r in rs if r["verification_status"] == "SOURCE_PENDING"]
               for n, rs in tables.items()}
    pkg_rep = json.loads((C / "verification_report.json").read_text()) if (C / "verification_report.json").exists() else {}
    return {
        "dataset": "C", "checks_total": len(results_c),
        "checks_passed": sum(r["passed"] for r in results_c),
        "passed": all(r["passed"] for r in results_c),
        "records_by_status": {n: dict(Counter(r["verification_status"] for r in rs)) for n, rs in tables.items()},
        "source_pending_records": pending,
        "package_report_claims": {"checks_total": pkg_rep.get("checks_total"), "checks_passed": pkg_rep.get("checks_passed"), "passed": pkg_rep.get("passed")},
        "checks": results_c,
    }


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rb = audit_b()
    rc = audit_c()
    (OUT / "audit_dataset_b.json").write_text(json.dumps(rb, indent=1) + "\n")
    (OUT / "audit_dataset_c.json").write_text(json.dumps(rc, indent=1) + "\n")
    for rep, tag in ((rb, "B"), (rc, "C")):
        print(f"Dataset {tag}: {rep['checks_passed']}/{rep['checks_total']} checks passed; package claims {rep['package_report_claims']}")
        for c in rep["checks"]:
            if not c["passed"]:
                print(f"  FAIL {c['check']}: {c['failures']} failures, e.g. {c['examples'][:2]}")
    return 0 if (rb["passed"] and rc["passed"]) else 1


if __name__ == "__main__":
    sys.exit(main())
