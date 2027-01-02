#!/usr/bin/env python3
"""Validates Dataset B from the files alone, then checks seed reproducibility.
Usage: python validate_dataset_b.py   (run from anywhere)"""
import csv, json, math, sys, hashlib, subprocess, tempfile, datetime as dt, statistics as st
from pathlib import Path
from collections import defaultdict
HERE=Path(__file__).resolve().parent; ROOT=HERE.parent; B=ROOT/"DATASET_B_SYNTHETIC"
OHLCV=["instrument_id","timestamp","open","high","low","close","volume","timeframe","scenario_id","market_regime","data_source","synthetic_flag"]
REQUIRED={"synthetic_daily_ohlcv.csv":OHLCV,"synthetic_5m_ohlcv.csv":OHLCV,
"synthetic_observation_events.csv":["event_id","instrument_id","event_timestamp","receive_timestamp","event_type","last_trade_price","bid_price","ask_price","trade_volume","spread","scenario_id","data_quality","synthetic_flag"],
"synthetic_market_regimes.csv":["scenario_id","instrument_id","start_timestamp","end_timestamp","regime_label","volatility_label","trend_label","synthetic_flag"],
"synthetic_corporate_events.csv":["event_id","instrument_id","event_type","event_timestamp","description","simulated_adjustment","scenario_id","synthetic_flag"],
"synthetic_data_quality_cases.csv":["case_id","issue_type","instrument_id","timestamp","expected_validation_result","description","scenario_id","synthetic_flag"]}
results=[]
def check(name,failures,n):
    results.append({"check":name,"items_checked":n,"failures":len(failures),"passed":not failures,"examples":[str(x) for x in failures[:5]]})
def rows(f):
    with open(B/f,newline="") as h: return list(csv.DictReader(h))
def ts(s): return dt.datetime.strptime(s,"%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=dt.timezone.utc)
def parses(s):
    try: ts(s); return True
    except ValueError: return False

data={f:rows(f) for f in REQUIRED}
for f,cols in REQUIRED.items():
    head=list(data[f][0].keys())
    check(f"required_columns:{f}",[c for c in cols if c not in head],len(cols))
    check(f"synthetic_flag:{f}",[r for r in data[f] if r["synthetic_flag"]!="true"],len(data[f]))
defs={d["scenario_id"]:d for d in json.load(open(B/"synthetic_scenario_definitions.json"))["scenarios"]}
for f in REQUIRED:
    check(f"scenario_ids_resolve:{f}",[r["scenario_id"] for r in data[f] if r["scenario_id"] not in defs],len(data[f]))
    if f!="synthetic_data_quality_cases.csv":
        check(f"instrument_matches_scenario:{f}",[r for r in data[f] if r["instrument_id"]!=defs[r["scenario_id"]]["instrument_id"]],len(data[f]))
beh=json.load(open(B/"synthetic_expected_behaviour.json"))["scenarios"]
check("expected_behaviour_covers_all",sorted(set(defs)^set(beh)),len(defs))
req=["scenario_id","category","description","instrument_id","parameters","difficulty","random_seed","known_limitations","data_quality_label","market_regime_labels","expected_behaviour","validation_criteria","objective"]
check("definition_fields",[(s,k) for s,d in defs.items() for k in req if k not in d],len(defs)*len(req))

daily=defaultdict(list); five=defaultdict(list)
for f,store,tf in [("synthetic_daily_ohlcv.csv",daily,"1d"),("synthetic_5m_ohlcv.csv",five,"5m")]:
    bad_ts,bad_ohlc,bad_vol,keys,dups,bad_tf,order,grid=[],[],[],set(),[],[],[],[]
    last={}
    for r in data[f]:
        if not parses(r["timestamp"]): bad_ts.append(r); continue
        t=ts(r["timestamp"]); o,h,l,c=(float(r[k]) for k in ("open","high","low","close")); v=int(r["volume"])
        if not(all(math.isfinite(x) and x>0 for x in (o,h,l,c)) and h>=max(o,c) and l<=min(o,c) and h>=l): bad_ohlc.append(r)
        if v<0: bad_vol.append(r)
        k=(r["instrument_id"],r["timeframe"],t)
        if k in keys: dups.append(k)
        keys.add(k)
        if r["timeframe"]!=tf: bad_tf.append(r)
        if r["instrument_id"] in last and t<=last[r["instrument_id"]]: order.append(k)
        last[r["instrument_id"]]=t
        if t.weekday()>4 or (tf=="5m" and not(10<=t.hour<16 and t.minute%5==0 and t.second==0)) or (tf=="1d" and t.time()!=dt.time(0,0)): grid.append(k)
        store[r["scenario_id"]].append((t,o,h,l,c,v))
    for nm,x in [("timestamps_parse",bad_ts),("ohlc_valid",bad_ohlc),("volume_non_negative",bad_vol),("no_duplicate_keys",dups),("timeframe_consistent",bad_tf),("chronological",order),("session_grid",grid)]:
        check(f"{nm}:{tf}",x,len(data[f]))
# 5m aggregates to daily
fail=[]; cnt=0
for s,bars in five.items():
    byday=defaultdict(list)
    for b in bars: byday[b[0].date()].append(b)
    dd={d[0].date():d for d in daily[s]}
    for day,bs in byday.items():
        cnt+=1
        agg=(bs[0][1],max(b[2] for b in bs),min(b[3] for b in bs),bs[-1][4],sum(b[5] for b in bs))
        if agg!=dd[day][1:]: fail.append((s,day,agg,dd[day][1:]))
check("five_minute_aggregates_to_daily",fail,cnt)
# events
events=defaultdict(list)
for r in data["synthetic_observation_events.csv"]: events[r["scenario_id"]].append(r)
causal=[];order=[];uniq=[];spread=[];labels=[];cnt=0
for s,ev in events.items():
    seen={}; prev=None
    for e in ev:
        cnt+=1; t,rcv=ts(e["event_timestamp"]),ts(e["receive_timestamp"])
        if rcv<t: causal.append(e["event_id"])
        if prev and rcv<prev: order.append(e["event_id"])
        prev=rcv
        if e["event_id"] in seen and e["data_quality"]!="DUPLICATE": uniq.append(e["event_id"])
        seen[e["event_id"]]=e
        if e["bid_price"]:
            b,a=float(e["bid_price"]),float(e["ask_price"])
            if not(a>b>0 and abs((a-b)-float(e["spread"]))<0.005): spread.append(e["event_id"])
        if e["data_quality"]=="DELAYED" and (rcv-t).total_seconds()<=10: labels.append(e["event_id"])
        if e["data_quality"]=="OK" and (rcv-t).total_seconds()>=1: labels.append(e["event_id"])
check("receive_not_before_event",causal,cnt); check("file_in_arrival_order",order,cnt)
check("event_id_unique_except_duplicates",uniq,cnt); check("bid_ask_spread_consistent",spread,cnt); check("delay_labels_consistent",labels,cnt)

def seq(e): return int(e["event_id"].rsplit("-",1)[1])
def metric(s,m,a):
    d=daily[s]; o=[x[1] for x in d]; c=[x[4] for x in d]; v=[x[5] for x in d]
    r=[0.0]+[math.log(c[i]/c[i-1]) for i in range(1,len(c))]
    gap=[0.0]+[math.log(o[i]/c[i-1]) for i in range(1,len(c))]
    sd=lambda x,y: st.pstdev(r[x:y])
    net=lambda x,y: math.log(c[y-1]/c[x-1])
    if m=="net": return net(a["a"],a["b"])
    if m=="abs_net": return abs(net(a["a"],a["b"]))
    if m=="std": return sd(a["a"],a["b"])
    if m=="std_ratio": return sd(a["a"],a["b"])/sd(a["c"],a["d"])
    if m=="block_std_increasing":
        x=[sd(i,i+a["k"]) for i in range(a["a"],a["b"],a["k"])]; return int(all(q>p for p,q in zip(x,x[1:])))
    if m=="efficiency": return abs(sum(r[a["a"]:a["b"]]))/sum(map(abs,r[a["a"]:a["b"]]))
    if m=="max_close_over_range": return max(c[a["c"]:a["d"]])/max(c[a["a"]:a["b"]])-1
    if m=="min_close_under_range": return min(c[a["c"]:a["d"]])/min(c[a["a"]:a["b"]])-1
    if m=="last_vs_range_high": return c[-1]/max(c[a["a"]:a["b"]])-1
    if m=="last_vs_range_low": return c[-1]/min(c[a["a"]:a["b"]])-1
    if m=="gap_count": return sum(abs(g)>a["threshold"] for g in gap[a["a"]:a["b"]])
    if m=="direction_changes": return sum(r[i]*r[i-1]<0 for i in range(a["a"]+1,a["b"]))
    if m=="unique_closes": return len(set(c[a["a"]:a["b"]]))
    if m=="flat_bars": return sum(d[i][1]==d[i][2]==d[i][3]==d[i][4] for i in range(a["a"],a["b"]))
    if m=="max_over_median_abs":
        x=[abs(q) for q in r[a["a"]:a["b"]]]; return max(x)/st.median(x)
    if m=="vol_ratio": return st.mean(v[a["a"]:a["b"]])/st.mean(v[a["c"]:a["d"]])
    if m=="return_at": return r[a["i"]]
    if m=="volume_at_ratio": return v[a["i"]]/st.mean(v[:60])
    if m=="gap_at": return gap[a["i"]]
    if m=="abs_gap_at": return abs(gap[a["i"]])
    if m=="missing_5m_bars":
        day=d[a["i"]][0].date(); return 72-sum(b[0].date()==day for b in five[s])
    if m=="weekday_holes":
        have={x[0].date() for x in d}; day=d[0][0].date(); n=0
        while day<d[-1][0].date():
            n+= day.weekday()<5 and day not in have; day+=dt.timedelta(1)
        return n
    if m=="quality_cases": return sum(q["scenario_id"]==s for q in data["synthetic_data_quality_cases.csv"])
    ev=events[s]
    if m=="ev_trades": return sum(e["event_type"]=="TRADE" for e in ev)
    if m in ("ev_quote_only_run","ev_same_price_run"):
        best=run=0; prev=None
        for e in ev:
            if m=="ev_quote_only_run": run = run+1 if e["event_type"]=="QUOTE" else 0
            elif e["event_type"]=="TRADE": run = run+1 if e["last_trade_price"]==prev else 1; prev=e["last_trade_price"]
            best=max(best,run)
        return best
    if m=="ev_one_sided_moves":
        q=[e for e in ev if e["event_type"]=="QUOTE"]; mv,fx=("bid_price","ask_price") if a["side"]=="bid" else ("ask_price","bid_price")
        return sum(x[mv]!=y[mv] and x[fx]==y[fx] for x,y in zip(q,q[1:]))
    if m=="ev_spread_ratio":
        q=[(ts(e["event_timestamp"]),float(e["spread"])) for e in ev if e["event_type"]=="QUOTE"]; cut=q[0][0].replace(hour=13,minute=0,second=0,microsecond=0)
        return st.mean(x for t,x in q if t>=cut)/st.mean(x for t,x in q if t<cut)
    if m=="ev_delayed": return sum((ts(e["receive_timestamp"])-ts(e["event_timestamp"])).total_seconds()>a["seconds"] for e in ev)
    if m=="ev_out_of_order":
        hi=None;n=0
        for e in ev:
            t=ts(e["event_timestamp"]); n+= hi is not None and t<hi; hi=t if hi is None else max(hi,t)
        return n
    if m=="ev_duplicates": return len(ev)-len({e["event_id"] for e in ev})
    if m=="ev_missing_seq":
        ids={seq(e) for e in ev}; return max(ids)-len(ids)
    if m=="ev_max_receive_gap_s": return max((ts(y["receive_timestamp"])-ts(x["receive_timestamp"])).total_seconds() for x,y in zip(ev,ev[1:]))
    if m=="ev_outside_session": return sum(not(10<=ts(e["event_timestamp"]).hour<16 or ts(e["event_timestamp"]).strftime("%H%M")=="1600") for e in ev)
    raise KeyError(m)
ops={">=":lambda x,y:x>=y,"<=":lambda x,y:x<=y,"==":lambda x,y:x==y}
fail=[];cnt=0
for s,d in defs.items():
    for c in d["validation_criteria"]:
        cnt+=1; val=metric(s,c["metric"],c["args"])
        if not ops[c["op"]](val,c["value"]): fail.append((s,d["scenario_type"],c["metric"],round(float(val),5),c["op"],c["value"]))
check("scenario_behaviour_criteria",fail,cnt)

# reference classifier proves the invalid cases really are invalid
known={d["instrument_id"] for d in defs.values()}
stored={}
for r in data["synthetic_5m_ohlcv.csv"]: stored[(r["instrument_id"],ts(r["timestamp"]))]=tuple(r[k] for k in ("open","high","low","close","volume"))
def classify(q):
    if q["injection_action"]=="REMOVE": return "FLAG_GAP" if (q["instrument_id"],ts(q["timestamp"])) in stored else "TARGET_NOT_FOUND"
    if q["instrument_id"] not in known or q["timeframe"]!="5m": return "REJECT"
    try: t=dt.datetime.fromisoformat(q["timestamp"].replace("Z","+00:00"))
    except ValueError: return "REJECT"
    if t.tzinfo is None or t.year>2050 or t.minute%5 or t.second: return "REJECT"
    try: o,h,l,c=(float(q[k]) for k in ("open","high","low","close")); v=int(q["volume"])
    except ValueError: return "REJECT"
    if v<0 or h<max(o,c) or l>min(o,c) or h<l: return "REJECT"
    if t.utcoffset()!=dt.timedelta(0): return "NORMALISE_THEN_DEDUPLICATE" if (q["instrument_id"],t.astimezone(dt.timezone.utc)) in stored else "UNMATCHED_OFFSET"
    if v==0: return "ACCEPT_WITH_FLAG"
    if stored.get((q["instrument_id"],t))==tuple(q[k] for k in ("open","high","low","close","volume")): return "SKIP_OR_REJECT_DUPLICATE"
    return "ACCEPT"
q=data["synthetic_data_quality_cases.csv"]
check("quality_cases_match_reference_classifier",[(x["case_id"],x["expected_validation_result"],classify(x)) for x in q if classify(x)!=x["expected_validation_result"]],len(q))
valid={(r["instrument_id"],r["timestamp"],r["open"],r["high"],r["low"],r["close"],r["volume"],r["timeframe"]) for f in ("synthetic_5m_ohlcv.csv","synthetic_daily_ohlcv.csv") for r in data[f]}
rej=[x for x in q if x["expected_validation_result"]=="REJECT"]
check("invalid_cases_isolated",[x["case_id"] for x in rej if tuple(x[k] for k in ("instrument_id","timestamp","open","high","low","close","volume","timeframe")) in valid],len(rej))
man=json.load(open(B/"synthetic_generation_manifest.json"))
check("manifest_hashes_match",[f for f,h in man["file_sha256"].items() if hashlib.sha256((B/f).read_bytes()).hexdigest()!=h],len(man["file_sha256"]))
check("manifest_row_counts_match",[f for f,n in man["row_counts"].items() if len(rows(f))!=n],len(man["row_counts"]))
check("ids_do_not_encode_outcomes",[d["scenario_id"] for d in defs.values() if any(w in d["scenario_id"]+d["instrument_id"] for w in ("UP","DOWN","VOL","SPLIT"))],len(defs))
allow=set(man["model_input_columns"]["ohlcv"])|set(man["model_input_columns"]["events"])
check("label_columns_excluded_from_model_inputs",sorted(allow&set(man["evaluation_only_columns"])),len(allow))
with tempfile.TemporaryDirectory() as td:
    p=subprocess.run([sys.executable,str(HERE/"generate_dataset_b.py"),td],capture_output=True,text=True)
    diff=[f for f,h in man["file_sha256"].items() if p.returncode or hashlib.sha256((Path(td)/f).read_bytes()).hexdigest()!=h]
check("seed_reproducibility_byte_identical",diff,len(man["file_sha256"]))
rep={"dataset":"B","executed_at":dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),"checks_total":len(results),"checks_passed":sum(r["passed"] for r in results),"passed":all(r["passed"] for r in results),
     "scope_note":"Leakage checks are structural (ID opacity, column allow-list, receive>=event). They cannot prove a consumer ignores label columns.","checks":results}
(B/"validation_report.json").write_text(json.dumps(rep,indent=1)+"\n")
print(rep["checks_passed"],"/",rep["checks_total"])
for r in results:
    if not r["passed"]: print("FAIL",r["check"],r["failures"],r["examples"])
sys.exit(0 if rep["passed"] else 1)
