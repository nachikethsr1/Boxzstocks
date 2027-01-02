#!/usr/bin/env python3
"""Deterministic generator for STOCKMIND V1.7 Dataset B. Every value is FICTIONAL.
Usage: python generate_dataset_b.py <output_dir>"""
import csv, json, sys, hashlib, math, datetime as dt
from pathlib import Path
import numpy as np

VERSION = "1.0.0"
SOURCE = "SYNTHETIC_STOCKMIND_GEN_1"
N, WARM, BARS, VARIANTS = 120, 60, 72, 3
UTC = dt.timezone.utc
BASE_VOL = 100000

def iso(t): return t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond//1000:03d}Z"

def weekdays(n, skip=()):
    d, out, i = dt.date(2001, 1, 1), [], 0
    while len(out) < n:
        if d.weekday() < 5:
            if i not in skip: out.append(d)
            i += 1
        d += dt.timedelta(1)
    return out

def block(rng, n, mu, sigma):
    """n returns with exactly the requested mean and standard deviation."""
    z = rng.standard_normal(n); z = (z - z.mean()) / z.std()
    return mu + sigma * z

def C(metric, op, value, **args): return {"metric": metric, "args": args, "op": op, "value": value}

# ---------------- scenario catalogue ----------------
T = []  # (category, name, difficulty, objective, criteria, behaviours, segments)
def S(cat, name, diff, obj, crit, beh, seg=None):
    T.append((cat, name, diff, obj, crit, beh, seg or [(60, 120, name, "NORMAL", "NONE")]))

def seg1(name, vol, trend): return [(60, 120, name, vol, trend)]
TR = "A_TREND"
S(TR,"STRONG_UPTREND","EASY","Persistent strong rise",[C("net",">=",0.3,a=60,b=120)],["IDENTIFY_TREND_UP"],seg1("TREND_UP","NORMAL","STRONG_UP"))
S(TR,"GRADUAL_UPTREND","MEDIUM","Slow rise",[C("net",">=",0.08,a=60,b=120),C("net","<=",0.16,a=60,b=120)],["IDENTIFY_TREND_UP"],seg1("TREND_UP","LOW","UP"))
S(TR,"STRONG_DOWNTREND","EASY","Persistent strong fall",[C("net","<=",-0.3,a=60,b=120)],["IDENTIFY_TREND_DOWN"],seg1("TREND_DOWN","NORMAL","STRONG_DOWN"))
S(TR,"GRADUAL_DOWNTREND","MEDIUM","Slow fall",[C("net","<=",-0.08,a=60,b=120),C("net",">=",-0.16,a=60,b=120)],["IDENTIFY_TREND_DOWN"],seg1("TREND_DOWN","LOW","DOWN"))
S(TR,"SIDEWAYS","MEDIUM","No net direction",[C("abs_net","<=",0.01,a=60,b=120)],["IDENTIFY_NO_TREND","RECORD_UNCERTAINTY"],seg1("RANGE","NORMAL","FLAT"))
S(TR,"TREND_REVERSAL","HARD","Up then down",[C("net",">=",0.12,a=60,b=90),C("net","<=",-0.12,a=90,b=120)],["UPDATE_REGIME_ON_NEW_EVIDENCE"],[(60,90,"TREND_UP","NORMAL","UP"),(90,120,"TREND_DOWN","NORMAL","DOWN")])
S(TR,"FALSE_BREAKOUT","HARD","Break above range that fails",[C("max_close_over_range",">=",0.02,a=60,b=90,c=90,d=94),C("last_vs_range_high","<=",0.0,a=60,b=90)],["RECORD_UNCERTAINTY","UPDATE_REGIME_ON_NEW_EVIDENCE"],[(60,90,"RANGE","LOW","FLAT"),(90,93,"BREAKOUT_ATTEMPT","HIGH","UP"),(93,100,"BREAKOUT_FAILURE","HIGH","DOWN"),(100,120,"RANGE","LOW","FLAT")])
S(TR,"FAILED_BREAKDOWN","HARD","Break below range that recovers",[C("min_close_under_range","<=",-0.02,a=60,b=90,c=90,d=94),C("last_vs_range_low",">=",0.0,a=60,b=90)],["RECORD_UNCERTAINTY","UPDATE_REGIME_ON_NEW_EVIDENCE"],[(60,90,"RANGE","LOW","FLAT"),(90,93,"BREAKDOWN_ATTEMPT","HIGH","DOWN"),(93,100,"BREAKDOWN_FAILURE","HIGH","UP"),(100,120,"RANGE","LOW","FLAT")])
S(TR,"CHOPPY_TREND","HARD","Weak drift buried in noise",[C("net",">=",0.08,a=60,b=120),C("efficiency","<=",0.25,a=60,b=120)],["RECORD_UNCERTAINTY"],seg1("CHOPPY","HIGH","WEAK_UP"))
S(TR,"TREND_INTERMITTENT_VOLATILITY","HARD","Trend with three volatility bursts",[C("net",">=",0.1,a=60,b=120),C("std_ratio",">=",2.5,a=70,b=75,c=60,d=70)],["IDENTIFY_VOL_EXPANSION"],[(60,70,"TREND_UP","LOW","UP"),(70,75,"VOL_BURST","HIGH","UP"),(75,90,"TREND_UP","LOW","UP"),(90,95,"VOL_BURST","HIGH","UP"),(95,110,"TREND_UP","LOW","UP"),(110,115,"VOL_BURST","HIGH","UP"),(115,120,"TREND_UP","LOW","UP")])
V = "B_VOLATILITY"
S(V,"EXTREMELY_LOW_VOLATILITY","MEDIUM","Near-still market",[C("std","<=",0.0012,a=60,b=120)],["IDENTIFY_LOW_VOLATILITY","AVOID_DIVIDE_BY_NEAR_ZERO"],seg1("QUIET","VERY_LOW","FLAT"))
S(V,"NORMAL_VOLATILITY","EASY","Control case",[C("std",">=",0.008,a=60,b=120),C("std","<=",0.012,a=60,b=120)],["BASELINE_NO_SPECIAL_ALERT"],seg1("NORMAL","NORMAL","FLAT"))
S(V,"GRADUALLY_INCREASING_VOLATILITY","MEDIUM","Volatility ramps up",[C("std_ratio",">=",4,a=110,b=120,c=60,d=70),C("block_std_increasing","==",1,a=60,b=120,k=10)],["IDENTIFY_VOL_EXPANSION"],[(60,90,"VOL_RISING","NORMAL","FLAT"),(90,120,"VOL_RISING","HIGH","FLAT")])
S(V,"SUDDEN_VOLATILITY_EXPANSION","MEDIUM","Step up in volatility",[C("std_ratio",">=",3,a=90,b=120,c=60,d=90)],["IDENTIFY_VOL_EXPANSION"],[(60,90,"NORMAL","LOW","FLAT"),(90,120,"VOL_EXPANSION","HIGH","FLAT")])
S(V,"VOLATILITY_CONTRACTION","MEDIUM","Step down in volatility",[C("std_ratio","<=",0.35,a=90,b=120,c=60,d=90)],["IDENTIFY_VOL_CONTRACTION"],[(60,90,"VOLATILE","HIGH","FLAT"),(90,120,"VOL_CONTRACTION","LOW","FLAT")])
S(V,"ALTERNATING_VOLATILITY_REGIMES","HARD","Calm and turbulent blocks alternate",[C("std_ratio",">=",3,a=70,b=80,c=60,d=70),C("std_ratio",">=",3,a=110,b=120,c=100,d=110)],["TRACK_REGIME_CHANGES"],[(60+10*i,70+10*i,"VOLATILE" if i%2 else "QUIET","HIGH" if i%2 else "LOW","FLAT") for i in range(6)])
S(V,"LARGE_PRICE_GAPS","HARD","Opening gaps",[C("gap_count",">=",3,a=60,b=120,threshold=0.05)],["DETECT_GAP"],seg1("GAPPY","HIGH","NONE"))
S(V,"TEMPORARY_VOLATILITY_SPIKE","MEDIUM","Short spike then normal",[C("std_ratio",">=",3,a=88,b=93,c=60,d=88),C("std_ratio",">=",3,a=88,b=93,c=93,d=120)],["IDENTIFY_VOL_EXPANSION","RETURN_TO_BASELINE"],[(60,88,"NORMAL","NORMAL","FLAT"),(88,93,"VOL_SPIKE","HIGH","FLAT"),(93,120,"NORMAL","NORMAL","FLAT")])
P = "C_PRICE_MOVEMENT"
def two(x,y): return [(60,80,"NORMAL","NORMAL","FLAT"),(80,83,x,"HIGH",x),(83,101,y,"NORMAL",y),(101,120,"NORMAL","NORMAL","FLAT")]
S(P,"DECLINE_THEN_RECOVERY","HARD","Crash and rebound",[C("net","<=",-0.15,a=80,b=83),C("net",">=",0.12,a=83,b=101)],["UPDATE_REGIME_ON_NEW_EVIDENCE"],two("SHARP_DOWN","RECOVERY"))
S(P,"DECLINE_THEN_FURTHER_DECLINE","HARD","Crash and continued fall",[C("net","<=",-0.15,a=80,b=83),C("net","<=",-0.1,a=83,b=101)],["IDENTIFY_TREND_DOWN"],two("SHARP_DOWN","CONTINUED_DOWN"))
S(P,"RISE_THEN_REVERSAL","HARD","Jump and give-back",[C("net",">=",0.15,a=80,b=83),C("net","<=",-0.12,a=83,b=101)],["UPDATE_REGIME_ON_NEW_EVIDENCE"],two("SHARP_UP","REVERSAL"))
S(P,"RISE_THEN_CONTINUATION","MEDIUM","Jump and follow-through",[C("net",">=",0.15,a=80,b=83),C("net",">=",0.1,a=83,b=101)],["IDENTIFY_TREND_UP"],two("SHARP_UP","CONTINUED_UP"))
S(P,"REPEATED_OSCILLATIONS","MEDIUM","Regular swings",[C("direction_changes",">=",10,a=60,b=120)],["AVOID_DECISION_FLIP_FLOP"],seg1("OSCILLATING","NORMAL","FLAT"))
S(P,"REPEATED_IDENTICAL_PRICES","MEDIUM","Closes drawn from three levels",[C("unique_closes","<=",3,a=70,b=100)],["RECOGNISE_UNCHANGED_PRICE","AVOID_DIVIDE_BY_NEAR_ZERO"],seg1("PINNED","VERY_LOW","FLAT"))
S(P,"UNCHANGED_EXTENDED","HARD","30 completely flat sessions",[C("flat_bars",">=",30,a=70,b=100)],["RECOGNISE_UNCHANGED_PRICE","AVOID_DIVIDE_BY_NEAR_ZERO","RECORD_UNCERTAINTY"],[(60,70,"NORMAL","NORMAL","FLAT"),(70,100,"UNCHANGED","ZERO","FLAT"),(100,120,"NORMAL","NORMAL","FLAT")])
S(P,"IRREGULAR_MOVEMENTS","HARD","Random jumps",[C("max_over_median_abs",">=",5,a=60,b=120)],["ROBUST_TO_OUTLIERS","RECORD_UNCERTAINTY"],seg1("IRREGULAR","HIGH","NONE"))
Q = "D_VOLUME"
def vs(name,a,b,vol="NORMAL",tr="FLAT"): return [(60,a,"NORMAL","NORMAL","FLAT"),(a,b,name,vol,tr)]+([(b,120,"NORMAL","NORMAL","FLAT")] if b<120 else [])
S(Q,"HIGH_VOLUME_INCREASE","MEDIUM","Rise on heavy volume",[C("net",">=",0.15,a=80,b=90),C("vol_ratio",">=",3,a=80,b=90,c=0,d=60)],["IDENTIFY_VOLUME_EXPANSION"],vs("HIGH_VOL_RISE",80,90,tr="UP"))
S(Q,"HIGH_VOLUME_DECLINE","MEDIUM","Fall on heavy volume",[C("net","<=",-0.15,a=80,b=90),C("vol_ratio",">=",3,a=80,b=90,c=0,d=60)],["IDENTIFY_VOLUME_EXPANSION"],vs("HIGH_VOL_FALL",80,90,tr="DOWN"))
S(Q,"LOW_VOLUME_MOVEMENT","HARD","Move on thin volume",[C("net",">=",0.1,a=80,b=100),C("vol_ratio","<=",0.3,a=80,b=100,c=0,d=60)],["RECORD_UNCERTAINTY","IDENTIFY_LOW_LIQUIDITY"],vs("THIN_MOVE",80,100,tr="UP"))
S(Q,"SUDDEN_VOLUME_EXPANSION","EASY","Volume step up",[C("vol_ratio",">=",3.5,a=90,b=120,c=60,d=90)],["IDENTIFY_VOLUME_EXPANSION"],vs("VOLUME_EXPANSION",90,120))
S(Q,"VOLUME_CONTRACTION","EASY","Volume step down",[C("vol_ratio","<=",0.3,a=90,b=120,c=60,d=90)],["IDENTIFY_LOW_LIQUIDITY"],vs("VOLUME_CONTRACTION",90,120))
S(Q,"PRICE_MOVE_UNUSUAL_VOLUME","HARD","Large move on tiny volume",[C("return_at",">=",0.08,i=90),C("volume_at_ratio","<=",0.2,i=90)],["RECORD_UNCERTAINTY","DETECT_ANOMALY"],vs("ANOMALY",90,91,"HIGH","UP"))
S(Q,"VOLUME_WITHOUT_PRICE","HARD","Volume surge, flat price",[C("vol_ratio",">=",3.5,a=80,b=100,c=0,d=60),C("std","<=",0.002,a=80,b=100)],["IDENTIFY_VOLUME_EXPANSION","RECORD_UNCERTAINTY"],vs("CHURN",80,100,"VERY_LOW"))
E = "E_OBSERVATION"
def ev(name,diff,obj,crit,beh): S(E,name,diff,obj,crit,beh,[(60,120,"NORMAL","NORMAL","FLAT")])
ev("NEW_TRADE_EVENT","EASY","Ordinary trade arrivals",[C("ev_trades",">=",70)],["UPDATE_LAST_PRICE_ON_TRADE"])
ev("QUOTE_WITHOUT_TRADE","MEDIUM","Long quote-only interval",[C("ev_quote_only_run",">=",50)],["QUOTE_MUST_NOT_CHANGE_LAST_TRADE"])
ev("TRADES_SAME_PRICE","EASY","Burst at one price",[C("ev_same_price_run",">=",20)],["COUNT_DISTINCT_TRADES_AT_SAME_PRICE"])
ev("BID_CHANGES","EASY","Bid moves, ask fixed",[C("ev_one_sided_moves",">=",15,side="bid")],["UPDATE_QUOTE_STATE"])
ev("ASK_CHANGES","EASY","Ask moves, bid fixed",[C("ev_one_sided_moves",">=",15,side="ask")],["UPDATE_QUOTE_STATE"])
ev("SPREAD_EXPANSION","MEDIUM","Spread widens",[C("ev_spread_ratio",">=",5)],["IDENTIFY_LOW_LIQUIDITY"])
ev("SPREAD_CONTRACTION","MEDIUM","Spread narrows",[C("ev_spread_ratio","<=",0.2)],["UPDATE_QUOTE_STATE"])
ev("DELAYED_OBSERVATIONS","HARD","Late delivery",[C("ev_delayed",">=",10,seconds=10)],["DETECT_DELAY","NO_LOOKAHEAD"])
ev("OUT_OF_ORDER_EVENTS","HARD","Older events arrive later",[C("ev_out_of_order",">=",8)],["PRESERVE_EVENT_ORDER","NO_LOOKAHEAD"])
ev("DUPLICATE_EVENTS","MEDIUM","Redelivered events",[C("ev_duplicates",">=",10)],["NO_DUPLICATE_PROCESSING","NO_DUPLICATE_DECISIONS"])
ev("MISSING_EVENTS","HARD","Sequence holes",[C("ev_missing_seq",">=",10)],["HANDLE_MISSING_DATA","RECORD_UNCERTAINTY"])
ev("STALE_OBSERVATIONS","HARD","Feed silence and an old quote",[C("ev_max_receive_gap_s",">=",3600)],["DETECT_STALE_DATA","NO_DECISION_ON_STALE_DATA"])
ev("MARKET_CLOSED_PERIODS","MEDIUM","Fictional holiday and off-session quotes",[C("ev_outside_session",">=",3),C("weekday_holes",">=",1)],["RESPECT_SESSION_CALENDAR"])
F = "F_DATA_QUALITY"
for nm,beh in [("MISSING_CANDLES","HANDLE_MISSING_DATA"),("DUPLICATE_CANDLES","IDEMPOTENT_IMPORT"),("INVALID_OHLC","REJECT_INVALID"),("NEGATIVE_VOLUME","REJECT_INVALID"),("ZERO_VOLUME","FLAG_UNUSUAL"),("INCORRECT_TIMESTAMPS","REJECT_INVALID"),("TIMESTAMP_GAPS","HANDLE_MISSING_DATA"),("INCOMPLETE_CANDLES","REJECT_INVALID"),("INCORRECT_INSTRUMENT_ID","REJECT_INVALID"),("MIXED_TIME_ZONES","NORMALISE_OR_REJECT_TIMEZONE"),("TIMEFRAME_CHANGES","REJECT_INVALID")]:
    S(F,nm,"MEDIUM",f"Validation handling: {nm}",[C("quality_cases",">=",5)],[beh,"REPORT_DO_NOT_SILENTLY_REPAIR","NO_DECISION_ON_INVALID_DATA"],[(60,120,"NORMAL","NORMAL","FLAT")])
G = "G_CORPORATE_ACTION"
def cg(name,obj,crit,beh): S(G,name,"HARD",obj,crit,beh,[(60,80,"NORMAL","NORMAL","FLAT"),(80,81,"CORPORATE_ACTION","NORMAL","NONE"),(81,120,"NORMAL","NORMAL","FLAT")])
cg("STOCK_SPLIT","Fictional 4-for-1 split",[C("gap_at","<=",-1.3,i=80)],["DO_NOT_TREAT_ADJUSTMENT_AS_MARKET_MOVE"])
cg("REVERSE_SPLIT","Fictional 1-for-10 reverse split",[C("gap_at",">=",2.2,i=80)],["DO_NOT_TREAT_ADJUSTMENT_AS_MARKET_MOVE"])
cg("DIVIDEND_ADJUSTMENT","Fictional 3% cash dividend ex-date",[C("gap_at","<=",-0.028,i=80),C("gap_at",">=",-0.033,i=80)],["APPLY_ADJUSTMENT_ONCE"])
cg("SYMBOL_CHANGE","Fictional ticker rename",[C("abs_gap_at","<=",0.02,i=80)],["KEEP_INSTRUMENT_IDENTITY"])
cg("TRADING_HALT","Fictional intraday halt",[C("missing_5m_bars",">=",20,i=80)],["NO_DECISION_DURING_HALT","HANDLE_MISSING_DATA"])
cg("EXCHANGE_LISTING_CHANGE","Fictional venue transfer",[C("abs_gap_at","<=",0.02,i=80)],["KEEP_INSTRUMENT_IDENTITY"])

# ---------------- price construction ----------------
def design(name, rng):
    sig = 0.01; r = np.concatenate([block(rng,WARM,0,sig), block(rng,N-WARM,0,sig)])
    gap = rng.normal(0, 0.0015, N); vm = np.ones(N); flat = set()
    def put(a,b,mu,s): r[a:b] = block(rng,b-a,mu,s)
    def path(a,levels):  # set log closes relative to close a-1
        prev = 0.0
        for k,l in enumerate(levels): r[a+k] = l - prev; prev = l
    x = name
    if x=="STRONG_UPTREND": put(60,120,0.008,0.008)
    elif x=="GRADUAL_UPTREND": put(60,120,0.002,0.005)
    elif x=="STRONG_DOWNTREND": put(60,120,-0.008,0.008)
    elif x=="GRADUAL_DOWNTREND": put(60,120,-0.002,0.005)
    elif x=="SIDEWAYS": put(60,120,0,0.006)
    elif x=="TREND_REVERSAL": put(60,90,0.006,0.006); put(90,120,-0.006,0.006)
    elif x in ("FALSE_BREAKOUT","FAILED_BREAKDOWN"):
        s = 1 if x=="FALSE_BREAKOUT" else -1
        lv = list(rng.uniform(-0.008,0.008,30)) + [s*0.035,s*0.055,s*0.065] + [s*v for v in (0.04,0.025,0.01,-0.005,-0.012,-0.018,-0.022)] + list(s*(-0.015)+rng.uniform(-0.004,0.004,20))
        path(60,lv); gap[60:]*=0.2
    elif x=="CHOPPY_TREND": put(60,120,0.002,0.022)
    elif x=="TREND_INTERMITTENT_VOLATILITY":
        for a,b in [(60,70),(70,75),(75,90),(90,95),(95,110),(110,115),(115,120)]: put(a,b,0.003,0.03 if b-a==5 and a!=115 else 0.005)
    elif x=="EXTREMELY_LOW_VOLATILITY": put(60,120,0,0.0008); gap[60:]*=0.1
    elif x=="NORMAL_VOLATILITY": put(60,120,0,0.01)
    elif x=="GRADUALLY_INCREASING_VOLATILITY":
        for i,s in enumerate([0.004,0.007,0.011,0.017,0.025,0.035]): put(60+10*i,70+10*i,0,s)
    elif x=="SUDDEN_VOLATILITY_EXPANSION": put(60,90,0,0.006); put(90,120,0,0.035)
    elif x=="VOLATILITY_CONTRACTION": put(60,90,0,0.03); put(90,120,0,0.005)
    elif x=="ALTERNATING_VOLATILITY_REGIMES":
        for i in range(6): put(60+10*i,70+10*i,0,0.028 if i%2 else 0.004)
    elif x=="LARGE_PRICE_GAPS":
        for i,g in [(70,0.08),(85,-0.08),(100,0.07)]: gap[i]=g; r[i]=g+rng.normal(0,0.004)
    elif x=="TEMPORARY_VOLATILITY_SPIKE": put(60,88,0,0.007); put(88,93,0,0.05); put(93,120,0,0.007)
    elif x.startswith("DECLINE") or x.startswith("RISE"):
        s = -1 if x.startswith("DECLINE") else 1
        r[80:83] = s*0.06
        m = {"DECLINE_THEN_RECOVERY":0.01,"DECLINE_THEN_FURTHER_DECLINE":-0.008,"RISE_THEN_REVERSAL":-0.01,"RISE_THEN_CONTINUATION":0.008}[x]
        put(83,101,m,0.004); vm[80:83]=3
    elif x=="REPEATED_OSCILLATIONS":
        path(60,[0.05*math.sin(2*math.pi*(k+1)/8)+rng.normal(0,0.002) for k in range(60)])
    elif x=="REPEATED_IDENTICAL_PRICES": gap[70:100]=0
    elif x=="UNCHANGED_EXTENDED": flat=set(range(70,100)); vm[70:100]=0.05
    elif x=="IRREGULAR_MOVEMENTS":
        put(60,120,0,0.004)
        for i in rng.choice(np.arange(62,118),6,replace=False): r[i]=rng.choice([-1,1])*0.05
    elif x in ("HIGH_VOLUME_INCREASE","HIGH_VOLUME_DECLINE"):
        put(80,90,0.02 if "INCREASE" in x else -0.02,0.004); vm[80:90]=4
    elif x=="LOW_VOLUME_MOVEMENT": put(80,100,0.008,0.003); vm[80:100]=0.2
    elif x=="SUDDEN_VOLUME_EXPANSION": vm[90:]=5
    elif x=="VOLUME_CONTRACTION": vm[90:]=0.2
    elif x=="PRICE_MOVE_UNUSUAL_VOLUME": r[90]=0.09; vm[90]=0.1
    elif x=="VOLUME_WITHOUT_PRICE": put(80,100,0,0.001); gap[80:100]*=0.1; vm[80:100]=5
    elif x=="STOCK_SPLIT": gap[80]=math.log(0.25); r[80]=gap[80]+rng.normal(0,0.005); vm[80:]=4
    elif x=="REVERSE_SPLIT": gap[80]=math.log(10); r[80]=gap[80]+rng.normal(0,0.005); vm[80:]=0.1
    elif x=="DIVIDEND_ADJUSTMENT": gap[80]=math.log(0.97); r[80]=gap[80]+rng.normal(0,0.004)
    elif x in ("SYMBOL_CHANGE","EXCHANGE_LISTING_CHANGE"): gap[80]=0.001
    return r, gap, vm, flat

def bars_for_day(rng, o, c, volume, flat, quiet):
    if flat:
        v = rng.multinomial(volume, np.ones(BARS)/BARS)
        return [[o,o,o,o,int(q)] for q in v]
    s = 0.0001 if quiet else max(abs(math.log(c/o))/8, 0.0012)
    w = np.concatenate([[0],np.cumsum(rng.normal(0,s,BARS))]); t = np.arange(BARS+1)/BARS
    p = o*np.exp(t*math.log(c/o) + w - t*w[-1]); p = np.round(p,2); p[0]=round(o,2); p[-1]=round(c,2)
    u = 1+1.5*(2*t[:-1]-1)**2; v = rng.multinomial(volume, u/u.sum())
    out=[]
    for i in range(BARS):
        a,b = float(p[i]), float(p[i+1])
        h = round(max(a,b)*(1+abs(rng.normal(0,s*0.4))),2); l = round(min(a,b)*(1-abs(rng.normal(0,s*0.4))),2)
        out.append([a,max(h,a,b),min(l,a,b),b,int(v[i])])
    return out

def build_events(rng, name, sid, iid, day, bars, prev_close):
    start = dt.datetime.combine(day, dt.time(10,0), UTC); ev=[]
    def add(t,kind,last,bid,ask,vol,q="OK",lat=None):
        ev.append({"t":t,"r":t+dt.timedelta(milliseconds=int(lat if lat is not None else rng.integers(20,200))),"type":kind,"last":last,"bid":bid,"ask":ask,"vol":vol,"q":q})
    add(start,"MARKET_OPEN",prev_close,None,None,None)
    last = prev_close
    for i,bar in enumerate(bars):
        bt = start+dt.timedelta(minutes=5*i)
        if name=="TRADING_HALT" and i==20: add(bt,"HALT",last,None,None,None)
        if name=="TRADING_HALT" and i==45: add(bt,"RESUME",last,None,None,None)
        if bar is None: continue
        o,h,l,c,v = bar
        half = max(0.01, round(c*0.0002,2))
        if name=="SPREAD_EXPANSION" and i>=36: half*=10
        if name=="SPREAD_CONTRACTION" and i<36: half*=10
        bid,ask = round(c-half,2), round(c+half,2)
        if name=="QUOTE_WITHOUT_TRADE" and 20<=i<40:
            for k in range(3):
                m = round(c+0.01*int(rng.integers(-3,4)),2)
                add(bt+dt.timedelta(seconds=60*k+5),"QUOTE",last,round(m-half,2),round(m+half,2),None)
            continue
        if name=="STALE_OBSERVATIONS" and 30<=i<45: continue
        if name in ("BID_CHANGES","ASK_CHANGES") and 20<=i<40:
            if i==20: fixed=(bid,ask)
            k=i-20
            if name=="BID_CHANGES": bid,ask = round(fixed[0]-0.01*(k%4),2), fixed[1]
            else: bid,ask = fixed[0], round(fixed[1]+0.01*(k%4),2)
        add(bt+dt.timedelta(seconds=30),"QUOTE",last,bid,ask,None)
        last = c
        add(bt+dt.timedelta(seconds=150),"TRADE",c,bid,ask,max(1,v//10))
        if name=="TRADES_SAME_PRICE" and i==30:
            for k in range(25): add(bt+dt.timedelta(seconds=151+k*2),"TRADE",c,bid,ask,int(rng.integers(1,500)))
    add(start+dt.timedelta(hours=6),"MARKET_CLOSE",last,None,None,None)
    ev.sort(key=lambda e:e["t"])
    for k,e in enumerate(ev,1): e["id"]=f"EV-{sid}-{k:05d}"
    pick = lambda k: [int(j) for j in rng.choice(np.arange(5,len(ev)-5,4), k, replace=False)]
    if name=="DELAYED_OBSERVATIONS":
        for j in pick(15): ev[j]["r"]=ev[j]["t"]+dt.timedelta(seconds=int(rng.integers(30,121))); ev[j]["q"]="DELAYED"
    if name=="OUT_OF_ORDER_EVENTS":
        for j in pick(10): ev[j]["r"]=ev[j+3]["t"]+dt.timedelta(seconds=1); ev[j]["q"]="OUT_OF_ORDER"
    if name=="DUPLICATE_EVENTS":
        for j in pick(12):
            d=dict(ev[j]); d["r"]=d["r"]+dt.timedelta(seconds=2); d["q"]="DUPLICATE"; ev.append(d)
    if name=="MISSING_EVENTS":
        gone=set(pick(12)); ev=[e for j,e in enumerate(ev) if j not in gone]
    if name=="STALE_OBSERVATIONS":
        old=[e for e in ev if e["type"]=="QUOTE" and e["t"]<start+dt.timedelta(minutes=150)][-1]
        d=dict(old); d["id"]=f"EV-{sid}-90001"; d["r"]=start+dt.timedelta(minutes=210); d["q"]="STALE"; ev.append(d)
    if name=="MARKET_CLOSED_PERIODS":
        for k,mins in enumerate([-30,-10,375,400]):
            t=start+dt.timedelta(minutes=mins); p=prev_close if mins<0 else last
            ev.append({"t":t,"r":t+dt.timedelta(milliseconds=50),"type":"QUOTE","last":p,"bid":round(p-0.05,2),"ask":round(p+0.05,2),"vol":None,"q":"OUTSIDE_SESSION","id":f"EV-{sid}-8000{k+1}"})
    ev.sort(key=lambda e:(e["r"],e["id"]))
    rows=[]
    for e in ev:
        sp = "" if e["bid"] is None else f"{e['ask']-e['bid']:.2f}"
        f2 = lambda x: "" if x is None else f"{x:.2f}"
        rows.append([e["id"],iid,iso(e["t"]),iso(e["r"]),e["type"],f2(e["last"]),f2(e["bid"]),f2(e["ask"]),"" if e["vol"] is None else e["vol"],sp,sid,e["q"],"true"])
    return rows

def quality_cases(name, sid, iid, five, daily_rows):
    """five: list of (ts,o,h,l,c,v) from the clean series; returns 6 cases."""
    out=[]
    for k in range(6):
        ts,o,h,l,c,v = five[10+k*17]
        row=[iid,ts,o,h,l,c,v,"5m"]; act="ADD"
        if name=="MISSING_CANDLES": issue,res,desc,act="MISSING_CANDLE","FLAG_GAP","Delete this bar from the series before import","REMOVE"
        elif name=="DUPLICATE_CANDLES": issue,res,desc="DUPLICATE_CANDLE","SKIP_OR_REJECT_DUPLICATE","Exact copy of an existing bar"
        elif name=="INVALID_OHLC":
            issue,res="INVALID_OHLC","REJECT"
            if k%3==0: row[3],row[4]=l,h if h!=l else h+1; row[3]=round(l-0.5,2); desc="high below low"
            elif k%3==1: row[2]=round(h+1,2); desc="open above high"
            else: row[5]=round(l-1,2); desc="close below low"
        elif name=="NEGATIVE_VOLUME": issue,res,desc="NEGATIVE_VOLUME","REJECT","Volume below zero"; row[6]=-int(v)-1
        elif name=="ZERO_VOLUME": issue,res,desc="ZERO_VOLUME","ACCEPT_WITH_FLAG","Legal candle with zero volume"; row[6]=0
        elif name=="INCORRECT_TIMESTAMPS":
            issue,res,desc="BAD_TIMESTAMP","REJECT","Impossible, off-grid or far-future timestamp"
            row[1]=["2001-13-01T10:00:00.000Z",ts[:11]+"10:02:17.000Z","2099-01-01T10:00:00.000Z"][k%3]
        elif name=="TIMESTAMP_GAPS": issue,res,desc,act="TIMESTAMP_GAP","FLAG_GAP",f"Delete 4 consecutive bars starting here","REMOVE"
        elif name=="INCOMPLETE_CANDLES": issue,res,desc="INCOMPLETE_CANDLE","REJECT","Required price field is empty"; row[2+k%4]=""
        elif name=="INCORRECT_INSTRUMENT_ID": issue,res,desc="UNKNOWN_INSTRUMENT","REJECT","Identifier not in the synthetic registry"; row[0]=["SYN:XSYN:UNKNOWN","","SYN:XSYN:f0000 "][k%3]
        elif name=="MIXED_TIME_ZONES":
            if k%2==0: issue,res,desc="NAIVE_TIMESTAMP","REJECT","No UTC offset"; row[1]=ts[:-1]
            else:
                t=dt.datetime.fromisoformat(ts.replace("Z","+00:00")).astimezone(dt.timezone(dt.timedelta(hours=5,minutes=30)))
                issue,res,desc="NON_UTC_OFFSET","NORMALISE_THEN_DEDUPLICATE","Same instant as a stored bar, written with +05:30"; row[1]=t.isoformat()
        elif name=="TIMEFRAME_CHANGES": issue,res,desc="TIMEFRAME_MISMATCH","REJECT","Unexpected timeframe inside a 5m batch"; row[7]=["15m","1m","1d"][k%3]
        row[2:6]=[f"{x:.2f}" if isinstance(x,float) else x for x in row[2:6]]
        out.append([f"QC-{sid}-{k+1:02d}",issue,row[0],row[1],res,desc,sid,"true"]+row[2:]+[act])
    return out

def wcsv(p, head, rows):
    with open(p,"w",newline="") as f:
        w=csv.writer(f,lineterminator="\n"); w.writerow(head); w.writerows(rows)
def wjson(p,o): Path(p).write_text(json.dumps(o,indent=1,sort_keys=True)+"\n")

def generate(out):
    out=Path(out); out.mkdir(parents=True,exist_ok=True)
    daily,five,events,regimes,corp,qc,defs,beh,seeds=[],[],[],[],[],[],[],{},{}
    n=0
    for ti,(cat,name,diff,obj,crit,behaviours,segs) in enumerate(T):
        for var in range(1,VARIANTS+1):
            n+=1; sid=f"SCN-{n:04d}"; iid=f"SYN:XSYN:F{n:04d}"; seed=170000+ti*10+var; seeds[sid]=seed
            rng=np.random.default_rng(seed)
            r,gap,vm,flat=design(name,rng)
            base=float(rng.uniform(40,400))
            dates=weekdays(N, skip=(100,) if name=="MARKET_CLOSED_PERIODS" else ())
            closes=base*np.exp(np.cumsum(r))
            if name=="REPEATED_IDENTICAL_PRICES":
                anchor=round(float(closes[69]),2)
                for i in range(70,100): closes[i]=anchor+0.01*int(rng.integers(0,3))
                r[100:]=r[100:]; closes[100:]=closes[99]*np.exp(np.cumsum(r[100:]))
            prev=round(base,2); intraday={}; days=[]
            for i in range(N):
                c=round(float(closes[i]),2)
                if i in flat: c=prev; closes[i]=c
                if name=="UNCHANGED_EXTENDED" and i>=100: c=round(float(prev*math.exp(r[i])),2)
                o=prev if i in flat else round(float(prev*math.exp(gap[i])),2)
                volume=int(BASE_VOL*vm[i]*math.exp(rng.normal(0,0.12)))
                quiet = name in ("EXTREMELY_LOW_VOLATILITY",) and i>=60
                quiet = quiet or (name=="VOLUME_WITHOUT_PRICE" and 80<=i<100) or (name=="REPEATED_IDENTICAL_PRICES" and 70<=i<100)
                bars=bars_for_day(rng,o,c,volume,i in flat,quiet)
                if name=="TRADING_HALT" and i==80:
                    for j in range(20,45): bars[j]=None
                live=[b for b in bars if b]
                d=[live[0][0],max(b[1] for b in live),min(b[2] for b in live),live[-1][3],sum(b[4] for b in live)]
                days.append(d); intraday[i]=(bars,prev); prev=d[3]
            label={}
            for a,b,lab,vl,tl in [(0,60,"BASELINE","NORMAL","FLAT")]+segs:
                for i in range(a,b): label[i]=lab
                regimes.append([sid,iid,f"{dates[a]}T00:00:00.000Z",f"{dates[b-1]}T00:00:00.000Z",lab,vl,tl,"true"])
            for i,d in enumerate(days):
                daily.append([iid,f"{dates[i]}T00:00:00.000Z",*[f"{x:.2f}" for x in d[:4]],d[4],"1d",sid,label[i],SOURCE,"true"])
            focus = 90 if name in ("FALSE_BREAKOUT","FAILED_BREAKDOWN","PRICE_MOVE_UNUSUAL_VOLUME","TREND_REVERSAL","SUDDEN_VOLATILITY_EXPANSION","SUDDEN_VOLUME_EXPANSION","VOLUME_CONTRACTION","VOLATILITY_CONTRACTION") else 80
            clean=[]
            for i in (focus-1,focus,focus+1):
                start=dt.datetime.combine(dates[i],dt.time(10,0),UTC)
                for j,b in enumerate(intraday[i][0]):
                    if b is None: continue
                    ts=iso(start+dt.timedelta(minutes=5*j))
                    vals=[f"{x:.2f}" for x in b[:4]]
                    five.append([iid,ts,*vals,b[4],"5m",sid,label[i],SOURCE,"true"]); clean.append((ts,*b))
            if cat=="E_OBSERVATION" or name=="TRADING_HALT":
                rows=build_events(rng,name,sid,iid,dates[focus],intraday[focus][0],intraday[focus][1])
                events+=rows
            if cat=="F_DATA_QUALITY": qc+=quality_cases(name,sid,iid,clean,days)
            if cat=="G_CORPORATE_ACTION":
                adj={"STOCK_SPLIT":"price_factor=0.25;share_factor=4","REVERSE_SPLIT":"price_factor=10;share_factor=0.1","DIVIDEND_ADJUSTMENT":"price_factor=0.97 (fictional dividend = 3% of prior close)","SYMBOL_CHANGE":f"symbol FIC{n:04d} -> FIX{n:04d}; instrument_id unchanged","TRADING_HALT":"halt 11:40:00Z; resume 13:45:00Z; 25 five-minute bars absent","EXCHANGE_LISTING_CHANGE":"venue XSYN -> XSYN2; instrument_id unchanged"}[name]
                et = "11:40:00.000Z" if name=="TRADING_HALT" else "10:00:00.000Z"
                corp.append([f"SCE-{sid}",iid,name,f"{dates[80]}T{et}",obj+" (simulated, for software testing only)",adj,sid,"true"])
            params={"daily_sessions":N,"warmup_sessions":WARM,"focus_session_index":focus,"base_price":round(base,4),"segments":[{"start_index":a,"end_index_exclusive":b,"regime":l} for a,b,l,_,_ in segs]}
            limits=["Fictional data; not calibrated to any real market","Segment noise is standardised, so realised mean/std are exact","Five-minute bars cover only 3 sessions around the focus day"]
            defs.append({"scenario_id":sid,"instrument_id":iid,"category":cat,"scenario_type":name,"variant":var,"objective":obj,"description":f"{obj}. Fictional instrument {iid}, variant {var}.","parameters":params,"expected_behaviour":behaviours,"validation_criteria":crit,"difficulty":diff,"random_seed":seed,"market_regime_labels":[s[2] for s in segs],"data_quality_label":"INVALID_CASES_ISOLATED" if cat=="F_DATA_QUALITY" else ("PERTURBED_EVENT_STREAM" if cat=="E_OBSERVATION" else "CLEAN"),"known_limitations":limits,"synthetic_flag":True})
            beh[sid]={"scenario_type":name,"must":behaviours+["DETERMINISTIC_REPLAY","NO_LOOKAHEAD"],"must_not":["PRESCRIBE_OR_SCORE_A_PROFITABLE_DECISION","TREAT_AS_REAL_MARKET_DATA"]}
    head=["instrument_id","timestamp","open","high","low","close","volume","timeframe","scenario_id","market_regime","data_source","synthetic_flag"]
    wcsv(out/"synthetic_daily_ohlcv.csv",head,daily); wcsv(out/"synthetic_5m_ohlcv.csv",head,five)
    wcsv(out/"synthetic_observation_events.csv",["event_id","instrument_id","event_timestamp","receive_timestamp","event_type","last_trade_price","bid_price","ask_price","trade_volume","spread","scenario_id","data_quality","synthetic_flag"],events)
    wcsv(out/"synthetic_market_regimes.csv",["scenario_id","instrument_id","start_timestamp","end_timestamp","regime_label","volatility_label","trend_label","synthetic_flag"],regimes)
    wcsv(out/"synthetic_corporate_events.csv",["event_id","instrument_id","event_type","event_timestamp","description","simulated_adjustment","scenario_id","synthetic_flag"],corp)
    wcsv(out/"synthetic_data_quality_cases.csv",["case_id","issue_type","instrument_id","timestamp","expected_validation_result","description","scenario_id","synthetic_flag","open","high","low","close","volume","timeframe","injection_action"],qc)
    wjson(out/"synthetic_scenario_definitions.json",{"classification":"SYNTHETIC","scenarios":defs})
    wjson(out/"synthetic_expected_behaviour.json",{"classification":"SYNTHETIC","scenarios":beh})
    files=sorted(p for p in out.iterdir() if p.name.startswith("synthetic_") and p.name!="synthetic_generation_manifest.json")
    counts={p.name:sum(1 for _ in open(p))-1 for p in files if p.suffix==".csv"}
    wjson(out/"synthetic_generation_manifest.json",{"generator_version":VERSION,"generation_timestamp":dt.datetime.now(UTC).isoformat(timespec="seconds"),"numpy_version":np.__version__,"classification":"SYNTHETIC","random_seeds":seeds,"row_counts":counts,"file_sha256":{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
        "scenario_type_count":len(T),"scenario_family_count":7,"scenario_count":n,"instrument_count":n,"date_ranges":{"daily":[min(x[1] for x in daily),max(x[1] for x in daily)],"5m":[min(x[1] for x in five),max(x[1] for x in five)]},"timeframes":["1d","5m","event"],
        "session":{"exchange":"XSYN (fictional)","timezone":"UTC","open":"10:00","close":"16:00","bars_per_session":BARS},
        "generation_parameters":{"daily_sessions_per_scenario":N,"warmup_sessions":WARM,"variants_per_type":VARIANTS,"base_volume":BASE_VOL,"seed_formula":"170000 + type_index*10 + variant"},
        "model_input_columns":{"ohlcv":["instrument_id","timestamp","open","high","low","close","volume","timeframe"],"events":["event_id","instrument_id","event_timestamp","receive_timestamp","event_type","last_trade_price","bid_price","ask_price","trade_volume","spread"]},
        "evaluation_only_columns":["scenario_id","market_regime","data_quality"],
        "known_limitations":["Not statistically realistic; no fitting to real markets","No cross-instrument correlation","No order book depth","60-session warmup is too short for longer indicator lookbacks"]})
    print(n,len(T),counts)

if __name__=="__main__": generate(sys.argv[1] if len(sys.argv)>1 else "DATASET_B_SYNTHETIC")
