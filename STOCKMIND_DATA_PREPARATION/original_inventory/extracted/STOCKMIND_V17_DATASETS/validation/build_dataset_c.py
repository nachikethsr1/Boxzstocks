#!/usr/bin/env python3
"""Builds Dataset C from the transcribed research findings below (accessed 2027-01-02).
No network access: values were read via web search/fetch and transcribed by hand."""
import csv, json, datetime as dt
from pathlib import Path
C=Path(__file__).resolve().parent.parent/"DATASET_C_INSTRUMENT_INTELLIGENCE"; C.mkdir(exist_ok=True)
D="2027-01-02"; V="VERIFIED_METADATA"; P="SOURCE_PENDING"; X="SEARCH_EXCERPT"; FD="FETCHED_DOCUMENT"
SEC="https://www.sec.gov/Archives/edgar/data/"
NSECSV="https://nsearchives.nseindia.com/content/indices/ind_nifty50list.csv"
manifest=[]
def note(kind,rid,url,name,status,doc,notes="",ev=X):
    manifest.append({"record_type":kind,"record_id":rid,"source_url":url,"source_name":name,"access_date":D,"verification_status":status,"document":doc,"evidence_level":ev,"limitations":notes})
def write(fn,head,rows):
    with open(C/fn,"w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,head,lineterminator="\n"); w.writeheader(); w.writerows([{k:r.get(k,"") for k in head} for r in rows])
EXN={"XNAS":"Nasdaq Stock Market","XNYS":"New York Stock Exchange","XNSE":"National Stock Exchange of India","XBOM":"BSE"}

# id, legal, common, ticker, mic, url, source name, doc, doc date, secondary, hq, website, ir, cik, note
US=[
("NVIDIA","NVIDIA Corporation","NVIDIA","NVDA","XNAS",SEC+"1045810/000104581024000144/nvda-20240607.htm","SEC EDGAR","Form 8-K","2024-06-07","https://nvidianews.nvidia.com/news/nvidia-announces-financial-results-for-first-quarter-fiscal-2025","US","","https://investor.nvidia.com","0001045810",""),
("APPLE","Apple Inc.","Apple","AAPL","XNAS",SEC+"320193/000119312520213158/d49399d8k.htm","SEC EDGAR","Form 8-K","2020-08-07","https://www.apple.com/newsroom/2020/07/apple-reports-third-quarter-results/","US","https://www.apple.com","https://investor.apple.com","0000320193","Listing evidence dates from 2020"),
("MICROSOFT","Microsoft Corporation","Microsoft","MSFT","XNAS",SEC+"831001/000095010325000046/dp223024_424b2-us2431577d.htm","SEC EDGAR","Third-party 424B2 (filed by another issuer) describing MSFT","2025","https://app.edgar.tools/tools/cik-lookup","","","","0000789019","Not a Microsoft filing; CIK from secondary lookup"),
("AMD","Advanced Micro Devices, Inc.","AMD","AMD","XNAS","https://ir.amd.com/sec-filings/content/0000002488-22-000031/0000002488-22-000031.pdf","AMD investor relations","Form 8-K","2022-02-14",SEC+"2488/000000248822000031/xilinxacquisitionclosepres.htm","US","https://www.amd.com","https://ir.amd.com","0000002488",""),
("AMAZON","Amazon.com, Inc.","Amazon","AMZN","XNAS","https://d18rn0p25nwr6d.cloudfront.net/CIK-0001018724/1fa7b6fe-5a32-4fd7-8429-317d06b34e6c.pdf","Amazon filing copy (CDN)","Form 8-K","2022-05-27",SEC+"19617/000121390026042593/ea0285878-01_424b2.htm","","","","0001018724",""),
("ALPHABET","Alphabet Inc.","Alphabet","GOOGL","XNAS",SEC+"1652044/000119312522167375/d294315d8k.htm","SEC EDGAR","Form 8-K","2022-06",SEC+"1652044/000165204422000068/googexhibit991q22022.htm","","","","0001652044","Class A only. Class C (GOOG) is a separate instrument not in this universe"),
("META","Meta Platforms, Inc.","Meta","META","XNAS","https://www.nasdaqtrader.com/TraderNews.aspx?id=ECA2022-125","Nasdaq Trader","Equity Corporate Actions Alert 2022-125","2022-06-03","https://investor.atmeta.com/investor-news/press-release-details/2022/Meta-Platforms-Inc.-to-Change-Ticker-Symbol-to-META-on-June-9/default.aspx","US","","https://investor.atmeta.com","0001326801","Class A"),
("TESLA","Tesla, Inc.","Tesla","TSLA","XNAS","https://ir.tesla.com/_flysystem/s3/sec/000156459022028207/tsla-8k_20220804-gen.pdf","Tesla investor relations","Form 8-K","2022-08-05","https://ir.tesla.com/press-release/tesla-announces-three-one-stock-split","US","","https://ir.tesla.com","0001318605","Listing evidence dates from 2022"),
("BERKSHIRE","Berkshire Hathaway Inc.","Berkshire Hathaway","BRK.B","XNYS","https://www.berkshirehathaway.com/qtrly/2ndqtr26.pdf","Berkshire Hathaway","Form 10-Q Q2 2026","2026-06-30","https://seekingalpha.com/filings/pdf/18884336","US","https://www.berkshirehathaway.com","","0001067983","Symbol BRK.B read from third-party copy of an earlier 10-Q; SEC/data vendors may write BRK-B; Class A is BRK.A")]
IN=[("RELIANCE","Reliance Industries Ltd.","Reliance Industries","RELIANCE","INE002A01018","Oil Gas & Consumable Fuels"),
("TCS","Tata Consultancy Services Ltd.","Tata Consultancy Services","TCS","INE467B01029","Information Technology"),
("INFOSYS","Infosys Ltd.","Infosys","INFY","INE009A01021","Information Technology"),
("HDFCBANK","HDFC Bank Ltd.","HDFC Bank","HDFCBANK","INE040A01034","Financial Services"),
("ICICIBANK","ICICI Bank Ltd.","ICICI Bank","ICICIBANK","INE090A01021","Financial Services"),
("SBI","State Bank of India","State Bank of India","SBIN","INE062A01020","Financial Services"),
("AIRTEL","Bharti Airtel Ltd.","Bharti Airtel","BHARTIARTL","INE397D01024","Telecommunication"),
("LT","Larsen & Toubro Ltd.","Larsen & Toubro","LT","INE018A01030","Construction"),
("WIPRO","Wipro","Wipro","WIPRO","",""),
("ITC","ITC Ltd.","ITC","ITC","INE154A01025","Fast Moving Consumer Goods")]
inst=[];comp=[]
for k,legal,common,t,mic,url,sn,doc,dd,sec2,hq,web,ir,cik,nt in US:
    iid=f"EQ:{mic}:{t}"; cid=f"CO-{k}"
    inst.append(dict(instrument_id=iid,company_id=cid,symbol=t,company_name=legal,exchange_code=mic,exchange_name=EXN[mic],country="US",currency="USD",asset_type="EQUITY",listing_status="LISTED",primary_source_url=url,secondary_source_url=sec2,verification_status=V,last_verified_at=D,
        source_document_date=dd,derived_fields="country;currency",pending_fields="sector;industry;isin_if_applicable",notes=nt))
    comp.append(dict(company_id=cid,legal_company_name=legal,common_name=common,country="US",headquarters_country=hq,official_website=web,investor_relations_url=ir,official_source_url=url,verification_status=V,last_verified_at=D,sec_cik=cik,
        pending_fields=";".join(n for n,v in [("headquarters_country",hq),("official_website",web),("investor_relations_url",ir),("sector",""),("industry","")] if not v)))
    note("instrument",iid,url,sn,V,doc,nt); note("company",cid,url,sn,V,doc,nt)
for k,legal,common,t,isin,sector in IN:
    iid=f"EQ:XNSE:{t}"; cid=f"CO-{k}"
    if t=="WIPRO":  # not in the fetched NIFTY 50 file and no research budget left: do not fill identifiers
        nt="Requested company. Not in the fetched NIFTY 50 file; symbol is an unchecked working value, ISIN/sector/legal name left unverified"
        inst.append(dict(instrument_id=iid,company_id=cid,symbol=t,company_name="Wipro",exchange_code="XNSE",exchange_name=EXN["XNSE"],country="IN",currency="INR",asset_type="EQUITY",verification_status=P,pending_fields="symbol;company_name;isin_if_applicable;sector;industry;listing_status",notes=nt))
        comp.append(dict(company_id=cid,common_name="Wipro",country="IN",verification_status=P,pending_fields="legal_company_name;sector;industry;official_website;investor_relations_url;official_source_url"))
        note("instrument",iid,"","none",P,"",nt,"NOT_CHECKED"); note("company",cid,"","none",P,"",nt,"NOT_CHECKED"); continue
    inst.append(dict(instrument_id=iid,company_id=cid,symbol=t,company_name=legal,exchange_code="XNSE",exchange_name=EXN["XNSE"],country="IN",currency="INR",asset_type="EQUITY",sector=sector,isin_if_applicable=isin,listing_status="LISTED",primary_source_url=NSECSV,verification_status=V,last_verified_at=D,
        source_document_date="2027-01-01 (stored copy)",derived_fields="country;currency",pending_fields="industry",notes="sector holds the NSE list's 'Industry' value; BSE listing not covered"))
    web="https://www.hdfcbank.com" if k=="HDFCBANK" else ""
    comp.append(dict(company_id=cid,legal_company_name=legal,common_name=common,country="IN",sector=sector,official_website=web,official_source_url=NSECSV,verification_status=V,last_verified_at=D,
        pending_fields="headquarters_country;industry;investor_relations_url"+("" if web else ";official_website")))
    note("instrument",iid,NSECSV,"NSE Indices constituent file",V,"ind_nifty50list.csv","",FD); note("company",cid,NSECSV,"NSE Indices constituent file",V,"ind_nifty50list.csv","",FD)

# ---- indices ----
def idx(iid,sym,name,mic,country,cur,status,url,sec2,nt,ev=X,pend=""):
    inst.append(dict(instrument_id=iid,symbol=sym,company_name=name,exchange_code=mic,exchange_name=EXN.get(mic,"Not exchange-listed (index provider)"),country=country,currency=cur,asset_type="INDEX",listing_status="NOT_APPLICABLE_INDEX",primary_source_url=url,secondary_source_url=sec2,verification_status=status,last_verified_at=D if status==V else "",derived_fields="country;currency",pending_fields=pend,notes=nt))
    note("instrument",iid,url,url.split("/")[2],status,name,nt,ev)
idx("IDX:XNSE:NIFTY50","NIFTY50","NIFTY 50","XNSE","IN","INR",V,NSECSV,"https://en.wikipedia.org/wiki/NIFTY_50","NIFTY50 is an internal working symbol; vendor symbols differ",FD)
idx("IDX:XBOM:SENSEX","SENSEX","BSE SENSEX","XBOM","IN","INR",P,"https://en.wikipedia.org/wiki/BSE_SENSEX","","Only a secondary source retrieved",pend="symbol;company_name")
idx("IDX:SPDJI:SPX","SPX","S&P 500","","US","USD",P,"https://www.spglobal.com/spdji/en/index-family/equity/developed-equity/developed-americas","","Name and provider seen on S&P DJI page; ticker SPX not confirmed from a retrieved page",pend="symbol")
idx("IDX:XNAS:NDX","NDX","Nasdaq-100","XNAS","US","USD",V,"https://www.nasdaq.com/sv/node/14635481","https://www.nasdaq.com/articles/when-performance-matters-nasdaq-100-vs-s-and-p-500-q4-2025","")

ICOLS="instrument_id,symbol,company_name,exchange_code,exchange_name,country,currency,asset_type,sector,industry,isin_if_applicable,listing_status,primary_source_url,secondary_source_url,verification_status,last_verified_at,company_id,source_document_date,derived_fields,pending_fields,notes".split(",")
write("instruments.csv",ICOLS,inst)
write("companies.csv","company_id,legal_company_name,common_name,country,headquarters_country,sector,industry,official_website,investor_relations_url,official_source_url,verification_status,last_verified_at,sec_cik,pending_fields".split(","),comp)

NYSEPDF="https://s2.q4cdn.com/154085107/files/doc_news/NYSE-Group-Announces-2027-2028-and-2029-Holiday-and-Early-Closings-Calendar-2026.pdf"
NSEC="https://nsearchives.nseindia.in/content/circulars/CMTR78111.pdf"
BSEN="https://www.bseindia.com/downloads/UploadDocs/Notices/20261222-8/20261222-8.pdf"
NASDSEC="https://stockmarkethours.org/nasdaq-holidays-2027"
INHRS="https://newsonair.gov.in/revised-cas-timings-fo-settlement-rules-to-take-effect-from-tomorrow/"
USHRS="https://www.nyse.com/trade/hours-calendars?os=__"
exch=[("XNAS","Nasdaq Stock Market","US","USD","America/New_York","","https://www.nasdaq.com","https://www.nasdaqtrader.com/TraderNews.aspx?id=ECA2022-125","Calendar source pending"),
("XNYS","New York Stock Exchange","US","USD","America/New_York",NYSEPDF,"https://www.nyse.com",USHRS,""),
("XNSE","National Stock Exchange of India","IN","INR","Asia/Kolkata",NSEC,"https://www.nseindia.com","https://www.nseindia.com/static/products-services/closing-auction-session",""),
("XBOM","BSE","IN","INR","Asia/Kolkata",BSEN,"https://www.bseindia.com",BSEN,"")]
rows=[]
for code,name,co,cur,tz,cal,web,ev_url,nt in exch:
    rows.append(dict(exchange_code=code,exchange_name=name,country=co,currency=cur,IANA_timezone=tz,trading_calendar_source=cal,official_website=web,verification_status=V,evidence_url=ev_url,notes=(nt+"; " if nt else "")+"MIC code and IANA zone are standard identifiers not checked against their registries"))
    note("exchange",code,ev_url,name,V,"exchange page/notice",rows[-1]["notes"])
write("exchanges.csv","exchange_code,exchange_name,country,currency,IANA_timezone,trading_calendar_source,official_website,verification_status,evidence_url,notes".split(","),rows)

# ---- corporate events ----
ev=[]
def E(n,iid,typ,ann,eff,desc,url,state,status=V,rec="",pay="",notes="",evl=X):
    co=next(i["company_id"] for i in inst if i["instrument_id"]==iid); eid=f"CE-{n:03d}"
    ev.append(dict(event_id=eid,instrument_id=iid,company_id=co,event_type=typ,announcement_date=ann,effective_date=eff,event_description=desc,official_source_url=url if status==V else "",verification_status=status,last_verified_at=D if status==V else "",record_date=rec,payment_date=pay,event_state=state,reference_url=url,date_notes=notes))
    note("corporate_event",eid,url,url.split("/")[2],status,typ,notes,evl)
NV=SEC+"1045810/000104581024000144/nvda-20240607.htm"; NVQ=SEC+"1045810/000104581024000124/nvda-20240428.htm"
NVR="https://nvidianews.nvidia.com/news/nvidia-announces-financial-results-for-first-quarter-fiscal-2025"; AP="https://www.apple.com/newsroom/2020/07/apple-reports-third-quarter-results/"
E(1,"EQ:XNAS:NVDA","STOCK_SPLIT","2024-05-22","2024-06-10","Ten-for-one forward stock split",NV,"COMPLETED",rec="2024-06-06",notes="Charter amendment effective 2024-06-07; effective_date is first split-adjusted trading day")
E(2,"EQ:XNAS:NVDA","DIVIDEND","2024-05-22","","Quarterly cash dividend raised from USD 0.04 to USD 0.10 per pre-split share",NVQ,"SCHEDULED_PER_SOURCE",rec="2024-06-11",pay="2024-06-28",notes="Ex-date not sourced")
E(3,"EQ:XNAS:NVDA","EARNINGS_ANNOUNCEMENT","2024-05-22","","Results for first quarter of fiscal 2025",NVR,"COMPLETED")
E(4,"EQ:XNAS:AAPL","STOCK_SPLIT","2020-07-30","2020-08-31","Four-for-one stock split",AP,"SCHEDULED_PER_SOURCE",rec="2020-08-24",notes="effective_date is the announced split-adjusted trading date")
E(5,"EQ:XNAS:AAPL","DIVIDEND","2020-07-30","","Cash dividend of USD 0.82 per pre-split share","https://www.apple.com/cf/newsroom/2020/07/apple-reports-third-quarter-results/","SCHEDULED_PER_SOURCE",rec="2020-08-10",pay="2020-08-13",notes="Ex-date not sourced")
E(6,"EQ:XNAS:AAPL","EARNINGS_ANNOUNCEMENT","2020-07-30","","Results for fiscal 2020 third quarter",AP,"COMPLETED")
E(7,"EQ:XNAS:GOOGL","STOCK_SPLIT","2022-02-01","2022-07-18","Twenty-for-one split effected as a stock dividend (all share classes)",SEC+"1652044/000119312522167375/d294315d8k.htm","COMPLETED",rec="2022-07-01",notes="Distribution after close 2022-07-15; completion confirmed by Q2 2022 results exhibit")
E(8,"EQ:XNAS:AMZN","STOCK_SPLIT","2022-03-09","2022-06-06","Twenty-for-one stock split",SEC+"1018724/000101872422000009/amzn-20220309.htm","SCHEDULED_PER_SOURCE",rec="2022-05-27",notes="effective_date is the expected split-adjusted trading date stated in the filing")
E(9,"EQ:XNAS:TSLA","STOCK_SPLIT","2022-08-05","2022-08-25","Three-for-one split effected as a stock dividend",SEC+"1318605/000156459022028207/tsla-ex991_6.htm","COMPLETED",rec="2022-08-17",notes="Completion referenced in Tesla Q3 2022 update")
E(10,"EQ:XNAS:META","SYMBOL_CHANGE","2022-05-31","2022-06-09","Class A ticker changes from FB to META","https://www.nasdaqtrader.com/TraderNews.aspx?id=ECA2022-125","SCHEDULED_PER_SOURCE")
E(11,"EQ:XNAS:META","COMPANY_NAME_CHANGE","2021-10-28","","Rebrand from Facebook to Meta announced","https://investor.atmeta.com/investor-news/press-release-details/2022/Meta-Platforms-Inc.-to-Change-Ticker-Symbol-to-META-on-June-9/default.aspx","ANNOUNCED",notes="Legal effective date not sourced")
E(12,"EQ:XNAS:AMD","ACQUISITION","2020-10-27","2022-02-14","AMD completes all-stock acquisition of Xilinx",SEC+"2488/000000248822000031/xilinxacquisitionclosepres.htm","COMPLETED")
E(13,"EQ:XNSE:HDFCBANK","BONUS_ISSUE","2025-07-19","2025-08-26","1:1 bonus issue","https://nsearchives.nseindia.com/corporate/HDFCBANK_19072025150252_SEintimationBMFinancial_Results19jul2025_FINAL.pdf","SCHEDULED_PER_SOURCE",rec="2025-08-27",notes="Dates of announcement and record from NSE filing; ex-date from Business Standard (secondary)")
E(14,"EQ:XNSE:RELIANCE","BONUS_ISSUE","2024-09-05","2024-10-28","1:1 bonus issue (press reports)","https://www.businesstoday.in/markets/stocks/story/reliance-industries-fixes-record-date-for-11-bonus-issue-details-here-450407-2024-10-16","SCHEDULED_PER_SOURCE",status=P,rec="2024-10-28",notes="Only secondary press retrieved; needs exchange filing")
write("corporate_events.csv","event_id,instrument_id,company_id,event_type,announcement_date,effective_date,event_description,official_source_url,verification_status,last_verified_at,record_date,payment_date,event_state,reference_url,date_notes".split(","),ev)

# ---- calendars, calendar year 2027 ----
US_H={"01-01":"New Year's Day","01-18":"Martin Luther King, Jr. Day","02-15":"Washington's Birthday","03-26":"Good Friday","05-31":"Memorial Day","06-18":"Juneteenth (observed)","07-05":"Independence Day (observed)","09-06":"Labor Day","11-25":"Thanksgiving Day","12-24":"Christmas Day (observed)"}
IN_H={"01-26":"Republic Day","03-10":"Id-Ul-Fitr","03-22":"Holi","03-26":"Good Friday","04-14":"Dr. Babasaheb Ambedkar Jayanti","04-15":"Shri Ram Navami","04-19":"Shri Mahavir Jayanti","05-17":"Bakri Id","06-16":"Muharram","10-29":"Diwali Laxmi Pujan"}
cal=[]
for code,tz,hol,url,status,op,cl,early in [("XNYS","America/New_York",US_H,NYSEPDF,V,"09:30","16:00",{"11-26"}),("XNAS","America/New_York",US_H,NASDSEC,P,"09:30","16:00",{"11-26"}),("XNSE","Asia/Kolkata",IN_H,NSEC,V,"09:15","15:30",set()),("XBOM","Asia/Kolkata",IN_H,BSEN,V,"09:15","15:30",set())]:
    day=dt.date(2027,1,1)
    while day.year==2027:
        k=day.strftime("%m-%d"); o,c,h="","",""; basis="OFFICIAL_HOLIDAY_NOTICE"
        if k in hol: s="HOLIDAY"; h=hol[k]
        elif day.weekday()>4: s="WEEKEND"; basis="STANDARD_WEEKEND_CLOSURE"
        else:
            s="SCHEDULED_OPEN"; o,c=op,cl; basis="DERIVED_NOT_IN_HOLIDAY_LIST"
            if k in early: s="EARLY_CLOSE"; c="13:00"; h="Day after Thanksgiving"; basis="OFFICIAL_HOLIDAY_NOTICE"
        if code.startswith("X") and tz=="Asia/Kolkata" and k=="10-29": s="HOLIDAY_SPECIAL_SESSION_TBA"; h="Diwali Laxmi Pujan (Muhurat session, timings to be notified)"
        if code=="XNAS": basis="SECONDARY_SOURCE_"+basis
        cal.append(dict(exchange_code=code,session_date=day.isoformat(),session_status=s,market_open_local=o,market_close_local=c,timezone=tz,holiday_name=h,official_source_url=url if status==V else "",verification_status=status,basis=basis,reference_url=url,hours_source_url=(INHRS if tz=="Asia/Kolkata" else USHRS) if o else ""))
        day+=dt.timedelta(1)
    note("trading_calendar",f"{code}-2027",url,url.split("/")[2],status,"2027 holiday calendar","Open days are derived from the holiday list; schedules can change",FD if code=="XNYS" else X)
write("trading_calendars.csv","exchange_code,session_date,session_status,market_open_local,market_close_local,timezone,holiday_name,official_source_url,verification_status,basis,reference_url,hours_source_url".split(","),cal)

# ---- data sources ----
src=[]
def S(pr,typ,url,cov,geo,cats,lic,com,status=V,access="FREE_TO_VIEW"):
    src.append(dict(source_id=f"SRC-{len(src)+1:02d}",provider_name=pr,source_type=typ,official_url=url,coverage=cov,geographic_scope=geo,data_categories=cats,access_date=D,licensing_notes=lic,commercial_use_status=com,verification_status=status,access_type=access))
    note("data_source",src[-1]["source_id"],url,pr,status,cov,lic)
NR="Terms of use not reviewed for this dataset"
S("US SEC EDGAR","GOVERNMENT_FILINGS",SEC+"1045810/000104581024000144/nvda-20240607.htm","Company filings","US","listing;corporate_events","US government site; automated access has its own fair-access policy (not reviewed)","REVIEW_REQUIRED")
S("NSE / NSE Indices","EXCHANGE",NSECSV,"Constituents, circulars, filings","IN","identifiers;calendar;events",NR+". Index and market data are commonly licensed","REVIEW_REQUIRED")
S("BSE","EXCHANGE",BSEN,"Holiday notice","IN","calendar",NR,"REVIEW_REQUIRED")
S("NYSE Group / ICE","EXCHANGE",NYSEPDF,"Holiday calendar","US","calendar",NR,"REVIEW_REQUIRED")
S("Nasdaq / Nasdaq Trader","EXCHANGE","https://www.nasdaqtrader.com/TraderNews.aspx?id=ECA2022-125","Corporate action alerts, index page","US","identifiers;events",NR+". Index weights/components offered by subscription","LICENCE_REQUIRED_FOR_INDEX_DATA")
S("S&P Dow Jones Indices","INDEX_PROVIDER","https://spglobal.com/spdji/en/about-us/","Index information","US","index_metadata","Provider states that indices are licensed and index data is by subscription","LICENCE_REQUIRED_FOR_INDEX_DATA")
S("Company investor-relations sites","COMPANY","https://investor.atmeta.com/investor-news/press-release-details/2022/Meta-Platforms-Inc.-to-Change-Ticker-Symbol-to-META-on-June-9/default.aspx","NVIDIA, Apple, AMD, Meta, Tesla, Berkshire, HDFC Bank","US;IN","events;company",NR,"REVIEW_REQUIRED")
S("All India Radio News (newsonair.gov.in)","GOVERNMENT_MEDIA",INHRS,"Indian regular trading hours","IN","trading_hours",NR,"REVIEW_REQUIRED")
S("Secondary publishers (Business Standard, Business Today, Wikipedia, Seeking Alpha, stockmarkethours.org, edgar.tools)","SECONDARY","https://en.wikipedia.org/wiki/BSE_SENSEX","Corroboration or pending records only","US;IN","various","Each publisher's own terms; not reviewed","REVIEW_REQUIRED",P)
write("data_sources.csv","source_id,provider_name,source_type,official_url,coverage,geographic_scope,data_categories,access_date,licensing_notes,commercial_use_status,verification_status,access_type".split(","),src)
(C.parent/"validation"/"source_manifest_c.json").write_text(json.dumps(manifest,indent=1)+"\n")

(C/"research_notes.md").write_text("""# Dataset C research notes (accessed 2027-01-02)

## How the research was done
Research was limited to 20 web search/fetch calls. Two documents were fetched in full (NSE NIFTY 50 CSV, NYSE 2027-2029 calendar release). Everything else was checked against excerpts returned by search (`evidence_level = SEARCH_EXCERPT`). Values were transcribed by hand into `build_dataset_c.py`. Source pages were not archived or hashed.

## Conflicts and discrepancies (kept, not silently resolved)
1. **NSE 2027 holidays.** instapdf.in (secondary) lists Holi on 23 March, Muharram on 15 June and a 1 November holiday. NSE circular NSE/CMTR/78111 and BSE notice 20261222-8 give 22 March, 16 June, and Balipratipada on Saturday 30 October. The official documents are used.
2. **NSE settlement vs trading holidays.** NSE Clearing circular 447/2026 has more weekday holidays (for example 19 February, 1 April). Those are settlement holidays. This calendar is for equity trading only.
3. **India trading hours around the Closing Auction Session (CAS).** CAS started in August 2026. Mock-trading circulars and an NSE static page show a 15:15 end of continuous trading for CAS securities. A government report dated 6 December 2026 says a revised framework keeps regular trading 09:15-15:30 for all stocks. The later statement is used. **Confirm against the SEBI circular of 15 October 2026 before relying on intraday session logic.** The auction itself is not modelled.
4. **NVIDIA split dates.** Charter amendment effective 2024-06-07; split-adjusted trading 2024-06-10. A secondary site gives 21 May as announcement date; the company says 22 May.
5. **Berkshire class B symbol.** BRK.B (exchange style) vs BRK-B (SEC/vendor style). BRK.B is canonical here; map BRK-B as an alias.
6. **Meta.** An earlier announced change to ticker MVRS did not take effect; FB changed to META.
7. **Nasdaq 100 exchange field.** NDX is recorded against XNAS as its publisher; it is not a tradable listing.

## Unfinished coverage
- Wipro: nothing verified.
- BSE SENSEX, S&P 500 ticker, Reliance bonus issue, Nasdaq 2027 calendar: SOURCE_PENDING.
- US sector/industry and ISINs, most headquarters and websites, Indian industry (sub-sector) and headquarters: blank.
- BSE listings of the Indian companies: not included.
- Corporate events are a small sample, not a complete history (no reverse splits, mergers of HDFC Ltd/HDFC Bank, ITC demerger, Microsoft events, etc.).
- Calendars cover 2027 only.
""")
print("inst",len(inst),"comp",len(comp),"events",len(ev),"cal",len(cal),"src",len(src))
