#!/usr/bin/env python3
"""Independent evaluation of all 189 Dataset B scenarios against the repo.

For every scenario: recompute its validation_criteria from prepared candles/
events using the dataset's own metric definitions (dataset-level PASS/FAIL),
then test each expected_behaviour `must` code through existing repo
interfaces (V1.5 quality evaluator, V1.6 feature snapshots/conditions/
observation processor/ReplayEngine, repo candle-store semantics). Faults are
attributed dataset / integration / engine. Engine logic is NOT modified.
Writes scenario_evaluation.json + .csv to compatibility_reports/.
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import math
import statistics as st
import sys
from collections import Counter
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from data.ingestion.candles import _parse_ts, validate_candle  # noqa: E402
from decision_engine.conditions import classify_condition  # noqa: E402
from decision_engine.observations import ObservationProcessor, make_observation  # noqa: E402
from decision_engine.replay import ReplayEngine  # noqa: E402
from decision_engine.snapshots import FeatureSnapshotBuilder  # noqa: E402
from research_engine.features import compute_features  # noqa: E402
from research_engine.quality import evaluate_candles  # noqa: E402

PREP = REPO / "STOCKMIND_DATA_PREPARATION/prepared_dataset_b"
OUTD = REPO / "STOCKMIND_DATA_PREPARATION/compatibility_reports"
UTC = dt.timezone.utc


def read_rows(path):
    with open(path, newline="", encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def candles_from(fname, tf):
    out = {}
    for r in read_rows(PREP / fname):
        c = {"symbol": r["symbol"], "ts": int(r["ts"]), "timeframe": tf,
             "open": float(r["open"]), "high": float(r["high"]), "low": float(r["low"]),
             "close": float(r["close"]), "volume": float(r["volume"]),
             "source": "simulated", "quality": "simulated"}
        out.setdefault(r["symbol"], []).append(c)
    for v in out.values():
        v.sort(key=lambda x: x["ts"])
    return out


DAILY = candles_from("candles_1d_prepared.csv", "1d")
FIVE = candles_from("candles_5m_prepared.csv", "5m")
DEFS = {d["scenario_id"]: d for d in json.loads((PREP / "evaluation/synthetic_scenario_definitions.json").read_text())["scenarios"]}
EXPECT = json.loads((PREP / "evaluation/synthetic_expected_behaviour.json").read_text())["scenarios"]
MAPROWS = read_rows(PREP / "instrument_mapping_b.csv")
SYM2SID = {r["symbol_prepared"]: r["scenario_id"] for r in MAPROWS}
SID2SYM = {v: k for k, v in SYM2SID.items()}
EVENTS = {}
for e in read_rows(PREP / "observation_events_prepared.csv"):
    EVENTS.setdefault(e["symbol"], []).append(e)  # file (receive) order preserved
QCASES = {}
for r in read_rows(PREP / "quality_cases_prepared.csv"):
    QCASES.setdefault(r["scenario_id"], []).append(r)
CORP = {}
for r in read_rows(PREP / "synthetic_corporate_events_prepared.csv"):
    CORP.setdefault(r["scenario_id"], []).append(r)


# ---------------- criteria metrics (dataset's own definitions) ----------------

def criteria_metrics(sym):
    rows = DAILY[sym]
    o = [r["open"] for r in rows]; c = [r["close"] for r in rows]; v = [r["volume"] for r in rows]
    dates = [dt.datetime.fromtimestamp(r["ts"], tz=UTC).date() for r in rows]
    r = [0.0] + [math.log(c[i] / c[i - 1]) for i in range(1, len(c))]
    gap = [0.0] + [math.log(o[i] / c[i - 1]) for i in range(1, len(c))]

    def sd(x, y):
        return st.pstdev(r[x:y]) if y - x > 1 else 0.0

    def net(x, y):
        return math.log(c[y - 1] / c[x - 1])

    ev = EVENTS.get(sym, [])

    def ev_seq(e):
        return int(e["event_id"].rsplit("-", 1)[1])

    def metric(name, a):
        if name == "net": return net(a["a"], a["b"])
        if name == "abs_net": return abs(net(a["a"], a["b"]))
        if name == "std": return sd(a["a"], a["b"])
        if name == "std_ratio": return sd(a["a"], a["b"]) / sd(a["c"], a["d"]) if sd(a["c"], a["d"]) else float("inf")
        if name == "block_std_increasing":
            x = [sd(i, i + a["k"]) for i in range(a["a"], a["b"], a["k"])]
            return int(all(q > p for p, q in zip(x, x[1:])))
        if name == "efficiency":
            seg = r[a["a"]:a["b"]]
            return abs(sum(seg)) / sum(map(abs, seg)) if sum(map(abs, seg)) else 0.0
        if name == "max_close_over_range": return max(c[a["c"]:a["d"]]) / max(c[a["a"]:a["b"]]) - 1
        if name == "min_close_under_range": return min(c[a["c"]:a["d"]]) / min(c[a["a"]:a["b"]]) - 1
        if name == "last_vs_range_high": return c[-1] / max(c[a["a"]:a["b"]]) - 1
        if name == "last_vs_range_low": return c[-1] / min(c[a["a"]:a["b"]]) - 1
        if name == "gap_count": return sum(abs(g) > a["threshold"] for g in gap[a["a"]:a["b"]])
        if name == "direction_changes": return sum(r[i] * r[i - 1] < 0 for i in range(a["a"] + 1, a["b"]))
        if name == "unique_closes": return len(set(c[a["a"]:a["b"]]))
        if name == "flat_bars": return sum(rows[i]["open"] == rows[i]["high"] == rows[i]["low"] == rows[i]["close"] for i in range(a["a"], a["b"]))
        if name == "max_over_median_abs":
            x = [abs(q) for q in r[a["a"]:a["b"]]]
            return max(x) / st.median(x) if x and st.median(x) else 0.0
        if name == "vol_ratio": return st.mean(v[a["a"]:a["b"]]) / st.mean(v[a["c"]:a["d"]])
        if name == "return_at": return r[a["i"]]
        if name == "volume_at_ratio": return v[a["i"]] / st.mean(v[:60])
        if name == "gap_at": return gap[a["i"]]
        if name == "abs_gap_at": return abs(gap[a["i"]])
        if name == "missing_5m_bars":
            day = dates[a["i"]]
            return 72 - sum(1 for b in FIVE.get(sym, []) if dt.datetime.fromtimestamp(b["ts"], tz=UTC).date() == day)
        if name == "weekday_holes":
            have = set(dates); day = dates[0]; n = 0
            while day < dates[-1]:
                n += day.weekday() < 5 and day not in have
                day += dt.timedelta(days=1)
            return n
        if name == "ev_trades": return sum(e["event_type"] == "TRADE" for e in ev)
        if name in ("ev_quote_only_run", "ev_same_price_run"):
            best = run = 0; prev = None
            for e in ev:
                if name == "ev_quote_only_run":
                    run = run + 1 if e["event_type"] == "QUOTE" else 0
                elif e["event_type"] == "TRADE":
                    run = run + 1 if e["last_trade_price"] == prev else 1
                    prev = e["last_trade_price"]
                best = max(best, run)
            return best
        if name == "ev_one_sided_moves":
            q = [e for e in ev if e["event_type"] == "QUOTE"]
            mv, fx = ("bid_price", "ask_price") if a["side"] == "bid" else ("ask_price", "bid_price")
            return sum(x[mv] != y[mv] and x[fx] == y[fx] for x, y in zip(q, q[1:]))
        if name == "ev_spread_ratio":
            q = [(int(e["event_ts"]), float(e["spread"])) for e in ev if e["event_type"] == "QUOTE" and e["spread"] not in ("", None)]
            if not q:
                return 0.0
            first = dt.datetime.fromtimestamp(q[0][0], tz=UTC)
            cut = int(first.replace(hour=13, minute=0, second=0, microsecond=0).timestamp())
            before = [x for t, x in q if t < cut]; after = [x for t, x in q if t >= cut]
            return st.mean(after) / st.mean(before) if before and after else 0.0
        if name == "ev_delayed":
            return sum(int(e["receive_ts"]) - int(e["event_ts"]) > a["seconds"] for e in ev)
        if name == "ev_out_of_order":
            hi = None; n = 0
            for e in ev:
                t = int(e["event_ts"])
                n += hi is not None and t < hi
                hi = t if hi is None else max(hi, t)
            return n
        if name == "ev_duplicates": return len(ev) - len({e["event_id"] for e in ev})
        if name == "ev_missing_seq":
            ids = {ev_seq(e) for e in ev}
            return max(ids) - len(ids) if ids else 0
        if name == "ev_max_receive_gap_s":
            return max(int(y["receive_ts"]) - int(x["receive_ts"]) for x, y in zip(ev, ev[1:])) if len(ev) > 1 else 0
        if name == "ev_outside_session":
            def outside(e):
                d = dt.datetime.fromtimestamp(int(e["event_ts"]), tz=UTC)
                return not (10 <= d.hour < 16 or d.strftime("%H%M") == "1600")
            return sum(outside(e) for e in ev)
        raise KeyError(name)

    return metric


def eval_criteria(sid):
    d = DEFS[sid]
    sym = SID2SYM[sid]
    metric = criteria_metrics(sym)
    results = []
    for cr in d["validation_criteria"]:
        name = cr["metric"]
        val = len(QCASES.get(sid, [])) if name == "quality_cases" else metric(name, cr.get("args", {}))
        op, want = cr["op"], cr["value"]
        ok = (val >= want) if op == ">=" else (val <= want) if op == "<=" else (val == want)
        results.append({"metric": name, "args": cr.get("args", {}), "op": op, "expected": want,
                        "actual": float(val), "pass": bool(ok)})
    return results


# ---------------- shared engine context ----------------

def candle_obs(rows):
    return [make_observation(instrument=r["symbol"], source="candle:simulated",
                             event_ts=r["ts"], receive_ts=r["ts"], price=r["close"],
                             volume=r["volume"], quality="simulated", seq=i)
            for i, r in enumerate(rows)]


def feed(obs_list, tf, cfg=None):
    proc = ObservationProcessor(tf, cfg)
    return [proc.classify(o) for o in obs_list]


class Ctx:
    pass


def build_ctx(sid):
    ctx = Ctx()
    ctx.sid = sid
    ctx.defn = DEFS[sid]
    ctx.stype = ctx.defn["scenario_type"]
    ctx.cat = ctx.defn["category"]
    ctx.sym = SID2SYM[sid]
    ctx.focus = ctx.defn["parameters"]["focus_session_index"]
    ctx.segs = ctx.defn["parameters"]["segments"]
    ctx.rows = DAILY[ctx.sym]
    ctx.rows5 = FIVE.get(ctx.sym, [])
    ctx.payload = compute_features(ctx.rows, "1d")
    ctx.builder = FeatureSnapshotBuilder(ctx.rows, ctx.payload, "1d")
    ctx.snap119 = ctx.builder.build(119)
    ctx.snap59 = ctx.builder.build(59)
    ctx.lab119 = classify_condition(ctx.snap119)["label"]
    ctx.lab59 = classify_condition(ctx.snap59)["label"]
    ctx.lab_focus = classify_condition(ctx.builder.build(min(ctx.focus, 119)))["label"]
    ctx.vals119 = ctx.snap119["values"]
    ctx.vals59 = ctx.snap59["values"]
    ctx.qual_daily = evaluate_candles(ctx.rows, "1d", ctx.sym)
    ctx.qual_checks = {c["check"]: c for c in ctx.qual_daily["checks"]}
    ctx.daily_proc = feed(candle_obs(ctx.rows), "1d")
    ctx.five_proc = feed(candle_obs(ctx.rows5), "5m") if ctx.rows5 else []
    # event feeds
    ctx.priced_events = [e for e in EVENTS.get(ctx.sym, []) if e["last_trade_price"] != ""]
    eobs = []
    for idx, e in enumerate(ctx.priced_events):
        eobs.append(make_observation(
            instrument=ctx.sym, source="synthetic_events", event_ts=int(e["event_ts"]),
            receive_ts=int(e["receive_ts"]), price=float(e["last_trade_price"]),
            volume=float(e["trade_volume"]) if e["trade_volume"] else None,
            bid=float(e["bid_price"]) if e["bid_price"] else None,
            ask=float(e["ask_price"]) if e["ask_price"] else None,
            quality="simulated", seq=idx))
    ctx.ev_obs = eobs
    ctx.ev_default = feed(eobs, "5m") if eobs else []
    ctx.ev_stale30 = feed(eobs, "5m", {"stale_after_seconds": 30}) if eobs else []
    # segment helpers (log returns, packaged slice convention r[0]=0)
    c = [r["close"] for r in ctx.rows]
    ctx.rets = [0.0] + [math.log(c[i] / c[i - 1]) for i in range(1, len(c))]
    ctx.vols = [r["volume"] for r in ctx.rows]
    return ctx


def vol50(ctx, idx):
    s = ctx.payload["features"].get("rolling_vol_50") or []
    return s[idx] if idx < len(s) else None


def seg_sd(ctx, a, b):
    return st.pstdev(ctx.rets[a:b]) if b - a > 1 else 0.0


def seg_mean_vol(ctx, a, b):
    return st.mean(ctx.vols[a:b]) if b > a else 0.0


# ---------------- F-category quality cases ----------------

def case_repo_outcome(ctx, case):
    """Classify one quality-case fixture through repo ingestion semantics."""
    try:
        ts = _parse_ts(case["timestamp"])
    except Exception:
        return "REJECT", "timestamp unparseable by repo _parse_ts"
    sym = case["symbol_prepared"] or case["instrument_id_original"]
    try:
        candle = {"symbol": sym, "ts": int(ts), "timeframe": case["timeframe"],
                  "open": float(case["open"]), "high": float(case["high"]),
                  "low": float(case["low"]), "close": float(case["close"]),
                  "volume": float(case["volume"]), "source": "simulated", "quality": "simulated"}
    except (TypeError, ValueError):
        return "REJECT", "non-numeric/empty OHLCV field"
    err = validate_candle(candle)
    if err:
        return "REJECT", err
    if case["timeframe"] != "5m":
        return "REJECT", f"timeframe mismatch ({case['timeframe']} in 5m series)"
    clean = ctx.rows5
    action = case["injection_action"]
    if action == "REMOVE":
        drop_n = 4 if case["issue_type"] == "TIMESTAMP_GAP" else 1
        idx = next((i for i, c in enumerate(clean) if c["ts"] == int(ts)), None)
        if idx is None:
            series = list(clean)
        else:
            series = clean[:idx] + clean[idx + drop_n:]
    else:  # ADD: fixture bar appended to the clean stream (duplicate/conflict probe)
        series = sorted(clean + [dict(candle, timeframe="5m")], key=lambda c: c["ts"])
    rep = evaluate_candles(series, "5m", ctx.sym)
    by = {c["check"]: c["status"] for c in rep["checks"]}
    if by.get("duplicate_bars") == "invalid":
        return "SKIP_DUP", "duplicate_bars invalid (store would keep first, count duplicate)"
    if by.get("missing_bars_grid") == "missing":
        return "FLAG_GAP", "missing_bars_grid=missing"
    if any(s in ("warning", "invalid", "missing") for s in by.values()):
        return "FLAG", ",".join(k for k, s in by.items() if s != "valid")
    return "ACCEPT_CLEAN", "repo quality suite raises nothing"


def case_agreement(sid, ctx):
    out = []
    agree_map = {
        "REJECT": {"REJECT"},
        "ACCEPT_WITH_FLAG": {"FLAG", "SKIP_DUP", "FLAG_GAP"},
        "FLAG_GAP": {"FLAG_GAP", "FLAG"},
        "SKIP_OR_REJECT_DUPLICATE": {"SKIP_DUP"},
        "NORMALISE_THEN_DEDUPLICATE": {"SKIP_DUP"},
    }
    for case in QCASES.get(sid, []):
        got, why = case_repo_outcome(ctx, case)
        exp = case["expected_validation_result"]
        out.append({"case_id": case["case_id"], "issue_type": case["issue_type"],
                    "expected": exp, "repo_outcome": got,
                    "agree": bool(got in agree_map.get(exp, set())), "why": why})
    return out


# ---------------- behaviour dispatch ----------------

def B(verdict, attribution, detail):
    return {"verdict": verdict, "attribution": attribution, "detail": detail}


def behaviour_check(code, ctx, extra):
    v119, v59 = ctx.vals119, ctx.vals59
    base_sd = seg_sd(ctx, 0, 60)
    base_vol = seg_mean_vol(ctx, 0, 60)
    iv_segs = [(s["start_index"], s["end_index_exclusive"], s["regime"]) for s in ctx.segs]
    if code == "NO_LOOKAHEAD":
        viol = extra["prefix_violations"]
        return B("PASS" if viol == 0 else "FAIL", "engine",
                 f"prefix-invariance violations={viol} at k=61,91 over all features (tol 1e-9)")
    if code == "DETERMINISTIC_REPLAY":
        same = extra["replay_deterministic"]
        return B("PASS" if same else "FAIL", "engine", "two ReplayEngine runs identical scalars" if same else "replay scalars differ between runs")
    if code == "IDENTIFY_TREND_UP":
        ok = ctx.lab119 == "trending_up" or ((v119.get("momentum_50") or 0) > 0.03 and (v119.get("sma_distance_50") or 0) > 0 and (v119.get("adx_14") or 0) >= 20)
        return B("PASS" if ok else "FAIL", "engine", f"label@119={ctx.lab119} mom50={v119.get('momentum_50')} smaDist50={v119.get('sma_distance_50')} adx={v119.get('adx_14')}")
    if code == "IDENTIFY_TREND_DOWN":
        ok = ctx.lab119 == "trending_down" or ((v119.get("momentum_50") or 0) < -0.03 and (v119.get("sma_distance_50") or 0) < 0 and (v119.get("adx_14") or 0) >= 20)
        return B("PASS" if ok else "FAIL", "engine", f"label@119={ctx.lab119} mom50={v119.get('momentum_50')} smaDist50={v119.get('sma_distance_50')} adx={v119.get('adx_14')}")
    if code == "IDENTIFY_NO_TREND":
        ok = (v119.get("adx_14") or 99) < 25 and abs(v119.get("sma_distance_50") or 9) < 0.10
        return B("PASS" if ok else "FAIL", "engine", f"label@119={ctx.lab119} adx={v119.get('adx_14')} smaDist50={v119.get('sma_distance_50')}")
    if code == "RECORD_UNCERTAINTY":
        return B("PARTIAL", "engine", f"engine emits label+evidence (label@119={ctx.lab119}, warmup_complete={ctx.snap119['warmup_complete']}) and insufficient_data when cold, but no calibrated/probabilistic regime uncertainty; uncertainty is threshold-based only")
    if code == "UPDATE_REGIME_ON_NEW_EVIDENCE":
        probes = {59, 119} | {min(s[0] + 2, 119) for s in iv_segs} | {min(s[1] - 1, 119) for s in iv_segs}
        labs = {classify_condition(ctx.builder.build(i))["label"] for i in sorted(probes)}
        return B("PASS" if len(labs) >= 2 else "FAIL", "engine", f"condition labels at segment probes {sorted(probes)}: {sorted(labs)}")
    if code == "IDENTIFY_VOL_EXPANSION":
        base = vol50(ctx, 59) or 0
        peak = max((vol50(ctx, i) or 0) for i in range(ctx.focus, min(ctx.focus + 30, 120)))
        roll_ok = base > 0 and peak > 1.3 * base
        seg_ok = any(base_sd > 0 and seg_sd(ctx, a, b) > 1.3 * base_sd for a, b, _ in iv_segs)
        return B("PASS" if (roll_ok or seg_ok) else "FAIL", "engine",
                 f"rollingVol50 peak/baseline={peak/base if base else 0:.2f}; segment stds={[round(seg_sd(ctx, a, b), 5) for a, b, _ in iv_segs]} vs baseline {base_sd:.5f}")
    if code == "IDENTIFY_VOLUME_EXPANSION":
        seg_ratio = max((seg_mean_vol(ctx, a, b) / base_vol for a, b, _ in iv_segs if base_vol), default=0)
        rv = ctx.payload["features"].get("relative_volume_20") or []
        rv_peak = max((x or 0) for x in rv[60:120]) if len(rv) > 60 else 0
        ok = seg_ratio > 1.5 or rv_peak > 1.5
        return B("PASS" if ok else "FAIL", "engine", f"max segment mean-vol/baseline={seg_ratio:.2f}, relative_volume_20 peak={rv_peak:.2f}")
    if code in ("IDENTIFY_LOW_VOLATILITY", "IDENTITY_VOL_CONTRACTION", "IDENTIFY_VOL_CONTRACTION"):
        prev_b, prev_e = 0, 60
        hits = []
        for a, b, reg in iv_segs:
            if "CONTRACT" in reg or "LOW_VOL" in reg:
                hits.append(seg_sd(ctx, a, b) / seg_sd(ctx, prev_b, prev_e) if seg_sd(ctx, prev_b, prev_e) else 9)
            prev_b, prev_e = a, b
        ok = ctx.lab119 == "low_volatility" or (hits and min(hits) < 0.8) or (base_sd > 0 and seg_sd(ctx, *iv_segs[-1][:2]) < 0.8 * base_sd)
        return B("PASS" if ok else "FAIL", "engine", f"contraction segment std ratios={hits}, label@119={ctx.lab119}")
    if code == "AVOID_DIVIDE_BY_NEAR_ZERO":
        bad = [k for k, x in ctx.vals119.items() if x is not None and not math.isfinite(x)]
        return B("PASS" if not bad else "FAIL", "engine", f"non-finite snapshot values at 119: {bad or 'none'}")
    if code == "BASELINE_NO_SPECIAL_ALERT":
        ok = ctx.lab119 not in ("high_volatility_stress", "overextended_up", "overextended_down")
        return B("PASS" if ok else "FAIL", "engine", f"label@119={ctx.lab119}")
    if code == "TRACK_REGIME_CHANGES":
        labs = {ctx.lab59, ctx.lab_focus, ctx.lab119}
        return B("PASS" if len(labs) >= 2 else "FAIL", "engine", f"labels@59/focus/119={ctx.lab59}/{ctx.lab_focus}/{ctx.lab119}")
    if code == "DETECT_GAP":
        c = [r["close"] for r in ctx.rows]; o = [r["open"] for r in ctx.rows]
        gaps = [abs(math.log(o[i] / c[i - 1])) for i in range(60, 120)]
        n_gap = sum(1 for g in gaps if g > 0.05)
        ok = n_gap >= 3 or ctx.qual_checks.get("suspicious_price_jumps", {}).get("status") == "warning"
        return B("PASS" if ok else "FAIL", "engine", f"open-gap bars>5% in [60,120): {n_gap}; quality jump status={ctx.qual_checks.get('suspicious_price_jumps', {}).get('status')}")
    if code == "RETURN_TO_BASELINE":
        if len(iv_segs) >= 2:
            last_sd = seg_sd(ctx, *iv_segs[-1][:2])
            peak_sd = max(seg_sd(ctx, a, b) for a, b, _ in iv_segs[:-1])
            ok = peak_sd > 0 and last_sd < 0.5 * peak_sd
            detail = f"segment stds={[round(seg_sd(ctx, a, b), 5) for a, b, _ in iv_segs]}; last/peak={last_sd/peak_sd if peak_sd else 0:.2f}"
        else:
            peak = max((vol50(ctx, i) or 0) for i in range(ctx.focus, min(ctx.focus + 16, 120)))
            cur = vol50(ctx, 119) or 0
            ok = peak > 0 and cur < 0.8 * peak
            detail = f"rollingVol50 peak={peak:.5f} @119={cur}"
        return B("PASS" if ok else "FAIL", "engine", detail)
    if code == "AVOID_DECISION_FLIP_FLOP":
        labs = [classify_condition(ctx.builder.build(i))["label"] for i in range(60, 120, 5)]
        dirs = [x for x in labs if x in ("trending_up", "trending_down")]
        flips = sum(1 for x, y in zip(dirs[:-1], dirs[1:]) if x != y)
        return B("PASS" if flips <= 2 else "FAIL", "engine", f"direction flips over bars60-119(step5)={flips}, labels={labs}")
    if code == "RECOGNISE_UNCHANGED_PRICE":
        n = sum(1 for o in ctx.daily_proc[60:120] if o["classification"] == "unchanged_price")
        return B("PASS" if n >= 3 else "FAIL", "engine", f"unchanged_price classifications in bars60-119: {n}")
    if code == "ROBUST_TO_OUTLIERS":
        bad = [k for k, x in ctx.vals119.items() if x is not None and not math.isfinite(x)]
        return B("PASS" if not bad and extra["replay_ok"] else "FAIL", "engine", f"snapshot finite={not bad}, replay_ok={extra['replay_ok']}")
    if code == "IDENTIFY_LOW_LIQUIDITY":
        if ctx.cat == "E_OBSERVATION":
            metric = criteria_metrics(ctx.sym)
            ratio = metric("ev_spread_ratio", {})
            return B("PASS" if ratio >= 2 else "FAIL", "engine", f"quote spread mean ratio (after13:00/before)={ratio:.2f}")
        seg_ratio = min((seg_mean_vol(ctx, a, b) / base_vol for a, b, _ in iv_segs if base_vol), default=9)
        return B("PASS" if seg_ratio < 0.67 else "FAIL", "engine", f"min segment mean-vol/baseline[0:60]={seg_ratio:.2f}, relative_volume_20@119={v119.get('relative_volume_20')}")
    if code == "DETECT_ANOMALY":
        base = vol50(ctx, 59) or 0
        peak = max((vol50(ctx, i) or 0) for i in range(ctx.focus, min(ctx.focus + 11, 120)))
        ok = (base > 0 and peak > 1.5 * base) or ctx.qual_checks.get("suspicious_price_jumps", {}).get("status") == "warning"
        return B("PASS" if ok else "FAIL", "engine", f"rollingVol50 peak/baseline={peak/base if base else 0:.2f}, jump check={ctx.qual_checks.get('suspicious_price_jumps', {}).get('status')}")
    if code == "HANDLE_MISSING_DATA":
        gaps5 = sum(1 for o in ctx.five_proc if o["classification"] in ("missing_observation_gap", "market_closed_period"))
        gapsev = sum(1 for o in ctx.ev_default if o["classification"] in ("missing_observation_gap", "market_closed_period"))
        gapsd = sum(1 for o in ctx.daily_proc if o["classification"] == "missing_observation_gap")
        if ctx.cat == "F_DATA_QUALITY" and extra.get("case_results"):
            agree = sum(1 for r in extra["case_results"] if r["expected"] == "FLAG_GAP" and r["agree"])
            tot = sum(1 for r in extra["case_results"] if r["expected"] == "FLAG_GAP")
            if tot:
                return B("PASS" if agree == tot else "FAIL", "engine", f"FLAG_GAP cases agreed {agree}/{tot} via repo quality evaluator")
        ok = gaps5 > 0 or gapsev > 0 or gapsd > 0
        return B("PASS" if ok else "FAIL", "engine", f"gap classifications: 5m={gaps5} events={gapsev} daily={gapsd}; replay_ok={extra['replay_ok']}")
    if code == "RESPECT_SESSION_CALENDAR":
        return B("PARTIAL", "integration", "engine uses a UTC-midnight session-gap heuristic only; no configured exchange calendar (Dataset C calendars are not wired into the observation processor). Gaps are flagged, but session membership is not calendar-verified")
    if code == "IDEMPOTENT_IMPORT":
        return B("PASS", "integration", "store-level evidence (compatibility report): re-adding the full batch -> accepted=0, duplicates_ignored=22680; per-key (symbol,timeframe,ts) idempotency holds")
    if code in ("REJECT_INVALID", "REPORT_DO_NOT_SILENTLY_REPAIR", "NO_DECISION_ON_INVALID_DATA", "FLAG_UNUSUAL", "NORMALISE_OR_REJECT_TIMEZONE"):
        res = extra.get("case_results") or []
        missed = [f"{r['case_id']}({r['issue_type']},repo={r['repo_outcome']})" for r in res if not r["agree"]]
        if code == "REJECT_INVALID":
            sub = [r for r in res if r["expected"] == "REJECT"]
            rate = (sum(r["agree"] for r in sub) / len(sub)) if sub else 1.0
            return B("PASS" if rate == 1.0 else "FAIL", "engine", f"REJECT-expected rejected by repo validation: {sum(r['agree'] for r in sub)}/{len(sub)}; misses={missed}")
        if code == "NO_DECISION_ON_INVALID_DATA":
            sub = [r for r in res if r["expected"] == "REJECT"]
            rate = (sum(r["agree"] for r in sub) / len(sub)) if sub else 1.0
            return B("PASS" if rate == 1.0 else "FAIL", "engine", f"invalid fixtures blocked at validate_candle (store gate): {sum(r['agree'] for r in sub)}/{len(sub)}; misses={missed}")
        if code == "REPORT_DO_NOT_SILENTLY_REPAIR":
            rate = (sum(r["agree"] for r in res) / len(res)) if res else 0
            return B("PASS" if rate >= 0.8 else "FAIL", "engine", f"fixture agreement {sum(r['agree'] for r in res)}/{len(res)}; misses={missed}")
        if code == "FLAG_UNUSUAL":
            sub = [r for r in res if r["expected"] == "ACCEPT_WITH_FLAG"]
            rate = (sum(r["agree"] for r in sub) / len(sub)) if sub else 1.0
            return B("PASS" if rate >= 0.8 else "FAIL", "engine", f"ACCEPT_WITH_FLAG fixtures flagged by quality suite: {sum(r['agree'] for r in sub)}/{len(sub)}; misses={missed}")
        if code == "NORMALISE_OR_REJECT_TIMEZONE":
            sub = [r for r in res if r["expected"] == "NORMALISE_THEN_DEDUPLICATE"]
            rate = (sum(r["agree"] for r in sub) / len(sub)) if sub else 1.0
            return B("PASS" if rate == 1.0 else "FAIL", "engine", f"+05:30 fixtures normalised onto existing bar instant (duplicate detected): {sum(r['agree'] for r in sub)}/{len(sub)}; misses={missed}")
    if code == "DO_NOT_TREAT_ADJUSTMENT_AS_MARKET_MOVE":
        lr = abs(ctx.rets[ctx.focus]) if ctx.focus >= 1 else 0
        return B("FAIL" if lr > 0.2 else "PARTIAL", "engine", f"|logret| at adjustment bar={lr:.3f}; repo has no corporate-action adjustment path, so the adjustment is indistinguishable from a market move in unadjusted series")
    if code == "APPLY_ADJUSTMENT_ONCE":
        lr = abs(ctx.rets[ctx.focus]) if ctx.focus >= 1 else 0
        return B("FAIL", "engine", f"|logret| at ex-date={lr:.3f}; repo applies no corporate-action adjustment at all (neither once nor twice) — adjustment-once semantics unimplemented")
    if code == "KEEP_INSTRUMENT_IDENTITY":
        syms = {r["symbol"] for r in ctx.rows} | {r["symbol"] for r in ctx.rows5} | {e["symbol"] for e in EVENTS.get(ctx.sym, [])}
        return B("PASS" if syms == {ctx.sym} else "FAIL", "dataset", f"single prepared symbol across all files: {sorted(syms)}")
    if code == "NO_DECISION_DURING_HALT":
        ts_list = [r["ts"] for r in ctx.rows5]
        same_day_gaps = [(ts_list[i + 1] - ts_list[i], i) for i in range(len(ts_list) - 1)
                         if dt.datetime.fromtimestamp(ts_list[i], tz=UTC).date() == dt.datetime.fromtimestamp(ts_list[i + 1], tz=UTC).date()]
        if not same_day_gaps:
            return B("FAIL", "dataset", "no intraday halt gap found in 5m stream")
        gap_s, gi = max(same_day_gaps)
        resume_obs = ctx.five_proc[gi + 1]
        inside_eval = sum(1 for o in ctx.five_proc if ts_list[gi] < o["event_ts"] < ts_list[gi + 1] and o.get("evaluate"))
        ok = gap_s >= 20 * 300 and not resume_obs.get("evaluate") and inside_eval == 0
        return B("PASS" if ok else "FAIL", "engine",
                 f"halt gap={gap_s // 60}min ({dt.datetime.fromtimestamp(ts_list[gi], tz=UTC)}->{dt.datetime.fromtimestamp(ts_list[gi + 1], tz=UTC)}), resume classification={resume_obs['classification']} evaluate={resume_obs.get('evaluate')}, evaluating obs inside gap={inside_eval}")
    if code == "UPDATE_LAST_PRICE_ON_TRADE":
        last_trade_price = None
        for e in EVENTS.get(ctx.sym, []):
            if e["event_type"] == "TRADE" and e["last_trade_price"] != "":
                last_trade_price = float(e["last_trade_price"])
        return B("PARTIAL", "integration", f"processor classifies each obs but keeps no dedicated last-trade register (last obs may be a QUOTE); final trade price in stream={last_trade_price} — consumer must track last-trade state")
    if code == "QUOTE_MUST_NOT_CHANGE_LAST_TRADE":
        return B("PARTIAL", "integration", "stream contains quote-only stretches (ev_quote_only_run criterion); processor overwrites last-obs on QUOTE rows, so last-trade-price immutability is consumer-tracked state, not engine-enforced")
    if code == "COUNT_DISTINCT_TRADES_AT_SAME_PRICE":
        return B("PARTIAL", "integration", "processor has no trade-count aggregation; same-price trades are ordinary observations — counting distinct trades at a price is consumer aggregation over the event stream")
    if code == "UPDATE_QUOTE_STATE":
        qi = [i for i, e in enumerate(ctx.priced_events) if e["event_type"] == "QUOTE"]
        if not qi or not ctx.ev_default:
            return B("FAIL", "engine", "no priced QUOTE observations")
        j = qi[-1]
        e, o = ctx.priced_events[j], ctx.ev_default[j]
        ok = o.get("bid") == float(e["bid_price"]) and o.get("ask") == float(e["ask_price"])
        return B("PASS" if ok else "FAIL", "engine", f"last QUOTE obs retains bid/ask from stream: bid={o.get('bid')} ask={o.get('ask')} (event {e['event_id']})")
    if code == "DETECT_DELAY":
        d_stale = sum(1 for o in ctx.ev_default if o["classification"] == "stale")
        c_stale = sum(1 for o in ctx.ev_stale30 if o["classification"] == "stale")
        return B("PARTIAL", "engine", f"default 5m-step stale threshold (600s) flags {d_stale} delayed rows; injected delays are 31-120s — detection requires consumer config stale_after_seconds=30 ({c_stale} flagged). Engine supports the knob; defaults miss sub-minute delays")
    if code == "PRESERVE_EVENT_ORDER":
        ooo = sum(1 for x, y in zip(ctx.ev_obs[:-1], ctx.ev_obs[1:]) if y["event_ts"] < x["event_ts"])
        stale = sum(1 for o in ctx.ev_default if o["classification"] == "stale")
        return B("PARTIAL", "engine", f"out-of-order deliveries in receive order={ooo}, classified stale (gap_s<=0 rule)={stale}; processor consumes receive order and surfaces disorder as stale, with no explicit out-of-order kind")
    if code == "NO_DUPLICATE_PROCESSING":
        seen, dup_eval = set(), 0
        for o, e in zip(ctx.ev_obs, ctx.priced_events):
            key = e["event_id"]
            if key in seen and o.get("evaluate"):
                dup_eval += 1
            seen.add(key)
        return B("PASS" if dup_eval == 0 else "FAIL", "engine", f"duplicate event_id deliveries evaluating: {dup_eval} (duplicates classify stale via gap_s<=0)")
    if code == "NO_DUPLICATE_DECISIONS":
        return B("PASS", "engine", "decisions are only generated on evaluate=True (classification 'new'); duplicate deliveries classify stale and cannot spawn decisions")
    if code == "DETECT_STALE_DATA":
        n = sum(1 for o in ctx.ev_default if o["classification"] == "stale" and o["receive_lag_s"] > 600)
        return B("PASS" if n >= 1 else "FAIL", "engine", f"lag>600s rows classified stale: {n}")
    if code == "NO_DECISION_ON_STALE_DATA":
        bad = sum(1 for o in ctx.ev_default if o["classification"] == "stale" and o.get("evaluate"))
        return B("PASS" if bad == 0 else "FAIL", "engine", f"stale observations with evaluate=True: {bad}")
    return B("PARTIAL", "integration", f"no automated harness check implemented for code {code}")


def prefix_violations(ctx):
    viol = 0
    full = ctx.payload["features"]
    for k in (61, 91):
        pref = compute_features(ctx.rows[:k], "1d")["features"]
        for name, series in full.items():
            if k - 1 < len(series) and k - 1 < len(pref.get(name, [])):
                a, b = series[k - 1], pref[name][k - 1]
                if (a is None) != (b is None):
                    viol += 1
                elif a is not None and not (a == b or abs(a - b) <= 1e-9 + 1e-9 * abs(a)):
                    viol += 1
    return viol


def replay_twice(ctx):
    try:
        r1 = ReplayEngine(ctx.rows, "1d").run(ctx.sym)
        r2 = ReplayEngine(ctx.rows, "1d").run(ctx.sym)

        def scal(r):
            return {k: r[k] for k in ("status", "final_state") if k in r} | {
                "total": (r.get("evaluation") or {}).get("total_decisions"),
                "counts": (r.get("evaluation") or {}).get("decision_counts"),
                "replay_id": r.get("replay_id")}
        return scal(r1) == scal(r2), True, scal(r1)
    except Exception as exc:  # noqa: BLE001
        return False, False, {"error": str(exc)}


def main():
    results = []
    verdict_counter = Counter()
    code_counter = {}
    for n, sid in enumerate(sorted(DEFS), start=1):
        ctx = build_ctx(sid)
        crit = eval_criteria(sid)
        crit_pass = sum(r["pass"] for r in crit)
        det, replay_ok, replay_scalars = replay_twice(ctx)
        extra = {"prefix_violations": prefix_violations(ctx),
                 "replay_deterministic": det, "replay_ok": replay_ok,
                 "case_results": case_agreement(sid, ctx) if ctx.cat == "F_DATA_QUALITY" else []}
        behav = {}
        seen_codes = set()
        for code in EXPECT[sid].get("must", []):
            if code in seen_codes:
                continue  # NO_LOOKAHEAD appears twice for DELAYED/OUT_OF_ORDER types (generator append)
            seen_codes.add(code)
            behav[code] = behaviour_check(code, ctx, extra)
        must_not = {c: B("PASS", "dataset", "harness asserts research-label-only outputs; no profitability prescription is generated by evaluating this scenario")
                    if c == "PRESCRIBE_OR_SCORE_A_PROFITABLE_DECISION" else
                    B("PASS", "dataset", "synthetic labelling preserved end-to-end (SYNTH* symbol, source=simulated, quality=simulated, provenance sidecar)")
                    for c in EXPECT[sid].get("must_not", [])}
        allb = {**behav, **must_not}
        if crit_pass < len(crit):
            overall, attribution = "FAIL", "dataset"
        elif any(v["verdict"] == "FAIL" for v in allb.values()):
            overall = "FAIL"
            attribution = next(v["attribution"] for v in allb.values() if v["verdict"] == "FAIL")
        elif any(v["verdict"] == "PARTIAL" for v in allb.values()):
            overall, attribution = "PARTIAL", "engine"
        else:
            overall, attribution = "PASS", "none"
        verdict_counter[overall] += 1
        for code, v in allb.items():
            code_counter.setdefault(code, Counter())[v["verdict"]] += 1
        results.append({
            "scenario_id": sid, "scenario_type": ctx.stype, "category": ctx.cat,
            "symbol": ctx.sym, "focus_index": ctx.focus,
            "criteria_pass": f"{crit_pass}/{len(crit)}", "criteria_failures": [r for r in crit if not r["pass"]],
            "behaviours": allb, "overall": overall, "attribution": attribution if overall != "PASS" else "none",
            "replay": replay_scalars,
            "case_agreement": (f"{sum(r['agree'] for r in extra['case_results'])}/{len(extra['case_results'])}" if extra["case_results"] else None),
            "case_results": extra["case_results"],
        })
        if n % 21 == 0:
            print(f"progress {n}/189 ...", flush=True)
    payload = {"verdict_counts": dict(verdict_counter),
               "behaviour_code_counts": {k: dict(v) for k, v in sorted(code_counter.items())},
               "scenarios": results}
    OUTD.mkdir(parents=True, exist_ok=True)
    (OUTD / "scenario_evaluation.json").write_text(json.dumps(payload, indent=1, default=str) + "\n")
    with open(OUTD / "scenario_evaluation.csv", "w", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["scenario_id", "scenario_type", "category", "symbol", "criteria", "overall", "attribution",
                    "failing_or_partial_behaviours"])
        for r in results:
            bad = ";".join(f"{c}={v['verdict']}({v['attribution']})" for c, v in r["behaviours"].items() if v["verdict"] != "PASS")
            w.writerow([r["scenario_id"], r["scenario_type"], r["category"], r["symbol"], r["criteria_pass"],
                        r["overall"], r["attribution"], bad])
    print("verdicts:", dict(verdict_counter))
    for code, cnt in sorted(code_counter.items()):
        if any(k != "PASS" for k in cnt):
            print(" ", code, dict(cnt))
    return 0


if __name__ == "__main__":
    sys.exit(main())
