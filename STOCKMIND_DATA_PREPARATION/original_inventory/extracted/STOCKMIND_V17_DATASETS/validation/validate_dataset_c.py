#!/usr/bin/env python3
"""Structural and consistency validation of Dataset C. It does NOT re-check facts online."""
import csv, json, re, sys, datetime as dt
from pathlib import Path
from collections import Counter
ROOT=Path(__file__).resolve().parent.parent; C=ROOT/"DATASET_C_INSTRUMENT_INTELLIGENCE"
load=lambda f:list(csv.DictReader(open(C/f,newline="",encoding="utf-8")))
I,Co,X,E,T,S=(load(f+".csv") for f in ("instruments","companies","exchanges","corporate_events","trading_calendars","data_sources"))
res=[]
def check(n,bad,cnt): res.append({"check":n,"items_checked":cnt,"failures":len(bad),"passed":not bad,"examples":[str(b) for b in bad[:5]]})
need={"instruments":(I,"instrument_id,symbol,company_name,exchange_code,exchange_name,country,currency,asset_type,sector,industry,isin_if_applicable,listing_status,primary_source_url,secondary_source_url,verification_status,last_verified_at"),
"companies":(Co,"company_id,legal_company_name,common_name,country,headquarters_country,sector,industry,official_website,investor_relations_url,official_source_url,verification_status,last_verified_at"),
"exchanges":(X,"exchange_code,exchange_name,country,currency,IANA_timezone,trading_calendar_source,official_website,verification_status"),
"corporate_events":(E,"event_id,instrument_id,company_id,event_type,announcement_date,effective_date,event_description,official_source_url,verification_status,last_verified_at"),
"trading_calendars":(T,"exchange_code,session_date,session_status,market_open_local,market_close_local,timezone,holiday_name,official_source_url,verification_status"),
"data_sources":(S,"source_id,provider_name,source_type,official_url,coverage,geographic_scope,data_categories,access_date,licensing_notes,commercial_use_status,verification_status")}
for n,(rows,cols) in need.items():
    check(f"required_columns:{n}",[c for c in cols.split(",") if c not in rows[0]],len(cols.split(",")))
    check(f"status_values:{n}",[r for r in rows if r["verification_status"] not in ("VERIFIED_METADATA","SOURCE_PENDING","UNVERIFIED")],len(rows))
def uniq(n,rows,key): check(f"unique:{n}",[k for k,v in Counter(tuple(r[x] for x in key) for r in rows).items() if v>1],len(rows))
uniq("instrument_id",I,["instrument_id"]); uniq("exchange_symbol",I,["exchange_code","symbol"]); uniq("company_id",Co,["company_id"]); uniq("exchange_code",X,["exchange_code"])
uniq("event_id",E,["event_id"]); uniq("event_content",E,["instrument_id","event_type","announcement_date"]); uniq("calendar_day",T,["exchange_code","session_date"]); uniq("source_id",S,["source_id"])
check("instrument_id_is_qualified",[r["instrument_id"] for r in I if not re.fullmatch(r"(EQ|IDX):[A-Z]+:[A-Z0-9.]+",r["instrument_id"]) or not r["instrument_id"].endswith(":"+r["symbol"])],len(I))
check("asset_types",[r for r in I if r["asset_type"] not in ("EQUITY","INDEX") or r["asset_type"]!=("EQUITY" if r["instrument_id"].startswith("EQ:") else "INDEX")],len(I))
check("currency_codes",[r for r in I+X if r["currency"] not in ("USD","INR")],len(I+X))
codes={r["exchange_code"] for r in X}; ids={r["instrument_id"]:r for r in I}; cids={r["company_id"] for r in Co}
check("instrument_exchange_refs",[r["instrument_id"] for r in I if r["exchange_code"] not in codes and not (r["asset_type"]=="INDEX" and not r["exchange_code"])],len(I))
check("equity_company_refs",[r["instrument_id"] for r in I if r["asset_type"]=="EQUITY" and r["company_id"] not in cids],len(I))
def isin_ok(s):
    if not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}[0-9]",s): return False
    d="".join(str(int(c,36)) for c in s); t=0
    for i,c in enumerate(reversed(d)):
        n=int(c)*(2 if i%2 else 1); t+=n//10+n%10
    return t%10==0
isins=[r for r in I if r["isin_if_applicable"]]
check("isin_check_digits",[r["isin_if_applicable"] for r in isins if not isin_ok(r["isin_if_applicable"])],len(isins))
for n,rows,u in [("instruments",I,"primary_source_url"),("companies",Co,"official_source_url"),("corporate_events",E,"official_source_url"),("trading_calendars",T,"official_source_url"),("data_sources",S,"official_url")]:
    v=[r for r in rows if r["verification_status"]=="VERIFIED_METADATA"]
    check(f"verified_has_source_url:{n}",[r for r in v if not r[u].startswith("https://")],len(v))
    if "last_verified_at" in rows[0]: check(f"verified_has_date:{n}",[r for r in v if not r["last_verified_at"]],len(v))
check("pending_fields_are_blank_or_record_pending",[(r["instrument_id"],f) for r in I if r["verification_status"]=="VERIFIED_METADATA" for f in r["pending_fields"].split(";") if f and r.get(f)],len(I))
check("event_refs",[r["event_id"] for r in E if r["instrument_id"] not in ids or ids[r["instrument_id"]]["company_id"]!=r["company_id"]],len(E))
def d(s):
    try: return dt.date.fromisoformat(s)
    except ValueError: return None
check("event_dates",[r["event_id"] for r in E for f in ("announcement_date","effective_date","record_date","payment_date") if r[f] and not d(r[f])],len(E))
check("event_date_order",[r["event_id"] for r in E if r["effective_date"] and d(r["effective_date"])<d(r["announcement_date"])],len(E))
check("calendar_exchange_refs",[r for r in T if r["exchange_code"] not in codes],len(T))
check("calendar_full_year",[c for c in codes if sum(r["exchange_code"]==c for r in T)!=365],len(codes))
bad=[]
for r in T:
    op=r["session_status"] in ("SCHEDULED_OPEN","EARLY_CLOSE"); w=d(r["session_date"]).weekday()>4
    if op!=bool(r["market_open_local"] and r["market_close_local"]) or (op and w) or (r["session_status"]=="WEEKEND" and not w): bad.append((r["exchange_code"],r["session_date"]))
check("calendar_status_consistency",bad,len(T))
sig=lambda c:[(r["session_date"],r["session_status"],r["market_close_local"]) for r in T if r["exchange_code"]==c]
check("NSE_and_BSE_calendars_agree",[] if sig("XNSE")==sig("XBOM") else ["differ"],365)
check("NYSE_and_Nasdaq_calendars_agree",[] if sig("XNYS")==sig("XNAS") else ["differ"],365)
def counts(rows): return dict(Counter(r["verification_status"] for r in rows))
by={n:counts(rows) for n,(rows,_) in need.items()}
rep={"dataset":"C","executed_at":dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),"checks_total":len(res),"checks_passed":sum(r["passed"] for r in res),"passed":all(r["passed"] for r in res),
"scope_note":"Structural/consistency checks only. URLs were not re-requested and facts were not re-verified by this script.","records_by_status":by,"checks":res,
"source_manifest":json.load(open(ROOT/"validation"/"source_manifest_c.json"))}
(C/"verification_report.json").write_text(json.dumps(rep,indent=1)+"\n")
B=json.load(open(ROOT/"DATASET_B_SYNTHETIC"/"validation_report.json"))
(ROOT/"validation"/"combined_validation_report.json").write_text(json.dumps({"generated_at":rep["executed_at"],"passed":rep["passed"] and B["passed"],"dataset_b":{k:B[k] for k in ("executed_at","checks_total","checks_passed","passed")},"dataset_c":{k:rep[k] for k in ("executed_at","checks_total","checks_passed","passed","records_by_status")}},indent=1)+"\n")
print(rep["checks_passed"],"/",rep["checks_total"]); print(json.dumps(by))
for r in res:
    if not r["passed"]: print("FAIL",r["check"],r["failures"],r["examples"])
sys.exit(0 if rep["passed"] else 1)
