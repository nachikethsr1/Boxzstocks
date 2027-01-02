# Dataset A — Licensing Quotations (primary evidence)

Verbatim or close excerpts captured during the 2027-01-02 audit.
`OFFICIAL_FETCHED` = full official page read this session (or the immediately
prior session same day). `OFFICIAL_SNIPPET` = official page text returned via
search/fetch summary — re-verify before any contractual reliance. No excerpt
here is legal advice.

## BharatStock — Terms & Conditions (https://bharatstockapi.com/terms) — OFFICIAL_FETCHED

Clause 28 (AI / Machine-Learning — What's Permitted), fetched this session:

> "**Querying the Services with an AI agent is always fine.** Calling the
> Services — including through our MCP server or API — so that an AI agent or
> application retrieves data to answer a user's query or drive a workflow at
> request time is a permitted use on any plan, subject to your plan's normal
> request and rate limits."
>
> "**Personal, internal model evaluation, backtesting, and statistical
> research is included on the Developer, Business, Pro and Institutional
> plans — no separate approval needed.** … you may, for your own personal and
> internal purposes, use the Data for model evaluation, validation,
> backtesting, and statistical research — including computing indicators and
> signals, generating forward-return labels, and evaluating, validating, or
> benchmarking a model or signal set against the Data. … (It is **not**
> included on the Free, Starter, or Growth plans …)"
>
> "**What still requires a separate written Model Training License:** using
> the Data to **train, fine-tune, ground, or embed** an
> artificial-intelligence, machine-learning, statistical, or large-language
> model, or to evaluate/benchmark or build a model, product, service, or
> dataset that you **distribute, license, sell, or embed in** a product or
> service, in each case requires our prior express written permission (a
> Model Training License). This applies regardless of the volume of Data used
> … and it applies with full force to **Exchange Data** regardless of tier.
> Nothing in this clause grants you any right to redistribute the Data …"

Clause 31 (Liquidated Damages & Injunctive Relief):

> "… using the data or any output to train, fine-tune, ground, or evaluate an
> AI/ML model without our express written permission … may recover liquidated
> damages equal to the **greater of**: (a) three (3) times the annual fees
> paid or payable …; (b) INR 10 per data record proven to have been
> unlicensedly redistributed … or used to train a model without permission;
> or (c) the fees we would have charged …"

Clauses 8/11/12 (fetched in the immediately prior session, same day — re-verify
verbatim before reliance): paid tiers may publicly display financials,
shareholding, corporate actions, insider/MF data, own derivatives/valuation
figures and names, but **Exchange Data** (EOD prices/OHLCV, index values,
bulk/block/FII-DII) requires the buyer's **own** NSE/BSE licence — the
subscription grants none; caching only while a paid subscription is active,
stop serving ≤30 days after lapse (private internal copies may be kept);
unlicensed exchange-data redistribution is a material breach with indemnity.

Clause 15 (attribution, fetched this session): "Data via BharatStock API"
acknowledgement required where data is publicly displayed; each record
carries source + as-of date.

## TrueData — Market Data API page (https://www.truedata.in/products/marketdataapi) — OFFICIAL_SNIPPET

> - "The Subscriber shall ensure that all data and information provided by
>   TrueData remain strictly confined to the Subscriber's own use and shall
>   not be shared, transmitted, redistributed, displayed, or otherwise made
>   available to any third party."
> - "TrueData does not provide market data for any kind of Gaming / Virtual
>   trading / Simulation usage, as per NSE & SEBI guidelines."
> - "Data is licensed solely for Personal / Proprietary Algo Trading,
>   Charting, and Analysis use of a single Subscriber."
> - "Any redistribution, commercial display, enterprise-wide access, or
>   third-party use of the data requires the requisite approval and/or
>   licensing from the respective stock exchange(s) prior to such use."
> - "This Data is for **Personal Charting Use** of a Single Subscriber only."
> - "In case of **any violation** … or objection … **by the exchanges**,
>   **TrueData** has the **right to terminate your subscription** without any
>   prior notice or intimation."

## Tiingo — Terms of Use (https://www.tiingo.com/tos/, Last Updated December 3, 2026) — OFFICIAL_FETCHED + OFFICIAL_SNIPPET

General licence (fetched): "… a limited license to reproduce portions of
Company Properties for the sole purpose of using the Services for your
personal or internal business purposes."

Section 1.6 (official snippet, app.tiingo.com/tos):

> "**(a) Starter Plans and Trial Plans.** If you use a Starter Plan or any
> free or paid trial plan … you may not write, save, archive, back up, or
> otherwise retain Tiingo Data in any persistent or durable storage. You may
> process Tiingo Data only transiently in volatile memory … **(b) Paid
> Plans.** While an eligible paid subscription plan other than a Starter Plan
> or Trial Plan … Company does not provide that exception for a Starter Plan
> or a Power Plan. **(c) Derived Products.** … you may create, retain, use,
> and distribute a Derived Product without separate written approval only if
> the Derived Product at all times satisfies both of the following
> requirements: (i) A Starter Plan or Trial Plan does not permit persistent
> storage of Derived Products … Company does not provide exceptions under
> this Section for a Starter Plan or a Power Plan. Only a Start-up,
> Enterprise, or Institutional account may receive an exception … under a
> separate written agreement."

This **contradicts** the original guide's claim (citing tiingo.com/tos) that
free/starter plans prohibit AI/ML training while a paid "Power" plan allows
internal-research training. The fetched current terms contain no such
AI-training sentences in the portions read; whether an AI clause exists later
in the document is `REQUIRES_REVIEW` (UQ-04).

## DalalOS — Licensing page (https://dalalos.in/data-api/licensing, 17 Nov 2026) — OFFICIAL_FETCHED (prior session, same day)

- "Every plan covers internal use: research, internal tools, models and
  alerts for your team."
- DalalOS holds **no licence** from NSE/BSE/any index provider; exchange
  prices and anything calculated from them are **internal use on every plan**
  (no public display of prices).
- Business+ may publicly show company-filing figures with credit only.
- NSE EOD tariff (Apr 2026): ₹1,00,000/yr **per medium** (website and app
  count separately); vendor needs NSE Data & Analytics written consent.

## Massive — Market Data Terms (https://massive.com/legal/market-data-terms-of-service) — OFFICIAL_SNIPPET

Close paraphrase (not verbatim): individual plans are personal,
non-commercial only; no redistribution, no derived-works/index creation
without a licence; **AI/ML training, fine-tuning or distillation is
explicitly prohibited unless expressly permitted**; on termination delete
data ≤30 days (unused backups ≤90 days); your own non-reconstructable
analyses may be kept. Business licensing via https://massive.com/business
(fetched: Stocks Business $2,499/mo).

## EODHD — personal vs commercial (https://eodhd.com/financial-apis/commercial-vs-personal-license-use) — OFFICIAL_SNIPPET

Close paraphrase: personal = own private investing only (quant
backtesting/screening/paper trading OK); no sharing account/key, selling,
redistributing, or displaying to others; transforming/aggregating/publishing
is not automatically allowed. Commercial = any business/on-behalf/
display-to-others use (separate licence; exchange reporting).

## Databento — User Agreement (eff. 2024-01-31) — OFFICIAL_SNIPPET

Close paraphrase: licence "solely for internal business purposes";
publication/distribution of covered data and furnishing derived information
constitutes Redistribution requiring provider terms/prior written approval
and attribution.

## algoseek — pricing/lease (https://algoseek.com/pricing/) — OFFICIAL_SNIPPET

Close paraphrase: prices from $1,500/mo; internal use ≤10 users; on term end
delete raw data, keep signals/derivatives that cannot be reverse-engineered;
fintech end-user display/redistribution requires separate exchange licensing
via sales. No AI-training clause found in fetched official material.

## Tick Data — licence agreements (official PDFs via tickdata.com) — OFFICIAL_SNIPPET

Close paraphrase: perpetual licence = internal business use only; no
distributing/renting/sublicensing; no service letting third parties access
the data; derived works publishable only if underlying data cannot be
extracted.
