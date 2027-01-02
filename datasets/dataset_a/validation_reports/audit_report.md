# STOCKMIND Dataset A — Audit Report (Stages 0–2)

Date: 2027-01-02 · Branch: `arena/fe1acb3d-boxzstocks` · Inspector role:
existing-package audit. **Originals in Drive were read only and are unchanged.**
Corrections exist only in `datasets/dataset_a/`.

## §1 Stage 0 — Drive inventory (what actually exists)

Accessible-Drive census (all drives + root + trash + shared drives; name and
full-text searches): **exactly 3 files exist.** No Dataset A folder, archive,
schema, manifest, or CSV exists in Drive. There is exactly **one** Dataset A
candidate and **one** version of it (Drive `version: 4`, created/modified
2027-01-02 within a minute). No ambiguity of version had to be resolved.

| Role | File | ID | Size | Disposition |
|---|---|---|---|---|
| **Dataset A original** | `Navigating Financial Data Licensing_ A Compliance-First Guide to Selecting Providers for AI Stock Market Modeling.md` | `16DK040NFQ30dHVjENfvKYTKq0w8mrkrB` | 59,891 B, md5 `534e432b…4755f` | Read in full; repo mirror (commit `4fe806f`) MD5 re-verified identical 2027-01-02. Sole basis of this package. |
| Dataset B+C archive (excluded) | `STOCKMIND_V17_DATASETS.zip` | `1gzTOyLTzdUErTpPvc2rQhFqvc1RdlL1v` | 1,236,063 B | Dataset B (synthetic) + C (metadata). Already audited/integrated in `4fe806f`. Not Dataset A; not re-opened here. |
| Unrelated (excluded) | `Large World and Performance Skill Library.md` | `1YVu6PpZOkkvWedlYhY13oMiAeWOmSIhB` | 15,194 B | Not a STOCKMIND dataset artefact. Excluded unread. |

Machine-readable inventory: `provenance/source_manifest.json`.

## §2 Stage 1 — Package contents

The original is a 126-line research/licensing guide with 5 sections and 5
embedded comparison tables: US provider evaluation; Indian provider
evaluation; AI/ML licensing comparative analysis; technical capabilities;
final recommendations (DalalOS + EODHD as starting options; Tick Data /
algoseek / Databento as ideal). Inline `[n]` citations have **no bibliography**
in the file.

| Expected artefact | Present in original? |
|---|---|
| Historical price records / OHLCV files | **No — zero records** |
| Provider CSV/JSON schemas (field-level) | No (narrative API mentions only) |
| Instrument/exchange ID scheme defined by project | No (provider symbols mentioned narratively) |
| Timestamp convention specified | No (provider conventions alluded to, not specified) |
| Corporate-action dataset | No (discussed narratively) |
| Provenance / chain-of-custody manifest | No |
| Licensing/source URLs | Partial — inline links, many to blogs/secondary pages |
| Validation or integration documentation | No |

**Determination: the existing Dataset A package is research and spec-level
analysis only. It contains no actual historical data of any kind.** Nothing in
it may be presented, ingested, or counted as market data.

## §3 Stage 2 — Claim-by-claim verification

Classification key: **V** Verified (official page fetched) · **P** Provider
claim (official snippet/marketing) · **U** Unverified · **A** Analyst
interpretation · **M** Missing. "Disposition" = how the corrected package
records it.

| # | Guide claim (short) | Guide src | Audit evidence | Class | Disposition in corrected package |
|---|---|---|---|---|---|
| 1 | Massive licence absolutely bans AI/ML training | [23] | Official Market Data Terms (snippet): training/fine-tuning/distilling prohibited unless expressly permitted | V | `EXPLICITLY_PROHIBITED`. Guide correct. |
| 2 | EODHD "Internal Use" $399/mo; deployment rights unclear | [37][39] | Official commercial-vs-personal page exists (snippet); $399 figure is from a secondary blog | P/U | Status `REQUIRES_WRITTEN_PERMISSION`; price marked secondary-only `REQUIRES_REVIEW` (UQ-01). |
| 3 | Tiingo free/starter ban AI training; paid Power allows internal research | [28] | Current official Tiingo Terms fetched 2027-01-02 contradict this: Starter/Trial bar persistent storage entirely; Power is excluded from the storage exception; no such AI sentences in fetched text | U (contradicted) | Claim **rejected**; status `UNCLEAR`; see quotations file (UQ-04). |
| 4 | algoseek: no explicit prohibition → likely permissible internal R&D | [12] | Official pricing/lease material: neither grant nor prohibition found | A | `UNCLEAR`; inference flagged, written confirmation required (UQ-10). |
| 5 | Databento licensing "likely encompasses" internal AI development | [30] | Official User Agreement: internal-business licence; furnishing derived info = Redistribution needing approval | A | `UNCLEAR` (internal) + `REQUIRES_WRITTEN_PERMISSION` (distribution). |
| 6 | EODHD up to 30+ years US history, some to 1972 | [11] | Blog source only; official pricing confirms 150k+ tickers & US 1m from 2004, not 1972 | U | Depth marked Unverified; not used. |
| 7 | Alpha Vantage 25+ years depth | [17][48] | Official docs snippet supports 1m intervals; depth not re-verified | P/U | `REQUIRES_REVIEW` (UQ-05). |
| 8 | Massive up to 20+ years on paid plans | [43] | Official pricing fetched: Advanced 20+ yr; archive from 2003-09-10, tier-gated | V | Recorded with tier gating. |
| 9 | algoseek tick/bar data since 2007 | [12] | Official pricing snippet | P | Recorded as provider claim. |
| 10 | Databento US stocks/ETFs since 2018 | [30] | Official pricing/docs: ticks from 2018-05-01; L0 16+ yrs; daily backfill to ≥2010 in progress | V (nuanced) | Guide shorthand corrected per-timeframe in availability matrix. |
| 11 | EODHD `adjusted_close` normalised splits+dividends | [11] | Official pricing fetched: dividends+splits on price plans | V | Recorded. |
| 12 | Alpha Vantage adjusted endpoint (splits+dividends) | [5][48] | Official documentation claim | P | Recorded as provider claim. |
| 13 | Massive "includes corporate actions" (adjustment implied) | [46] | Official KB fetched: REST split-adjusted default, **no dividend adjustment**, flat files unadjusted | Guide materially incomplete | **Corrected**: adjustment documented as split-only. |
| 14 | algoseek nightly proprietary adjustment factors (ERP) | [12] | Official pricing snippet | P | Recorded as provider claim. |
| 15 | TrueData: "Personal Charting Use"; gaming/virtual/simulation prohibited; termination rights | [9][14] | Official product page snippet, verbatim bullets captured | V | `UNCLEAR` AI status with verbatim evidence; guide correct. |
| 16 | DalalOS: internal use covers "models… for your team" → viable starting point | [24] | Official licensing page fetched confirms quote **and** states DalalOS holds no NSE/BSE licence; prices+derived internal-only on every plan — caveat absent from guide | V quote / A conclusion | Allowance recorded internal-only with caveat; **UQ-07** legal review before reliance. |
| 17 | BharatStock requires separate written Model Training License | [26] | Terms cl.28 fetched verbatim this session + cl.31 damages | V | Guide correct (and understated: internal *evaluation* allowed Developer+). Statuses per cl.28 matrix rows. |
| 18 | Tick Data NSE from 2012-01-02, BSE from 2015-05-19, 1m bars | [33][34] | Official product-page snippets | P | Recorded as provider claims; price UNVERIFIED. |
| 19 | ICE NSE Consolidated History up to 15 years tick | [35] | Not confirmed from fetched official sources in this audit (generic ≤30yr claims only) | U | Downgraded; `REQUIRES_REVIEW` (UQ-08). |
| 20 | Zerodha ~2000d daily / Upstox Jan-2022 intraday depths | [27] | Secondary blog only; official docs not fetched | U | Secondary-tier rows; UQ-09. |
| 21 | "Message-Centric Protocol" (MCP) servers from EODHD/Massive | [3] | MCP = Model Context Protocol; provider MCP offerings not verified on official pages here (BharatStock MCP server is documented in its terms) | A/U | Terminology corrected; claim not relied on. |
| 22 | EU AI Act €15M/3% fines; Thomson Reuters v. Ross; CA transparency act | [18][19][21] | Law-firm/blog secondary sources in guide; no primary verification this audit | U | Retained only as leads; UQ-12. Not a legal finding. |
| 23 | Opendatabay / CSIMarket explicit AI-training licences exist | [22][40] | Not fetched in this audit | U | Noted as leads (UQ-12); no provider row created from them. |
| 24 | Avoid scraped unofficial sources (`nsepython` etc.) | [7][8] | Consistent with project integrity policy | A | Policy retained in integration guide regardless of source tier. |
| 25 | BharatStock paid = 11+ yrs history | [26] | Official pricing snippet tier; **daily-limit figures conflict** between its pricing and reference pages | P + conflict | Recorded with conflict flag (UQ-03). |
| 26 | DalalOS adjusted from official bhavcopy (splits/bonuses) | [24] | Official API/pricing fetched prior session | P | Recorded as provider claim. |
| 27 | EODHD data aggregated incl. OTC/P2P → indicative quotes | [47] | Secondary blog | U | Recorded Unverified; affects trust weighting only. |
| 28 | TrueData/BharatStock support exchange-disambiguated NSE/BSE data | [9][26] | TrueData official snippets (exchange products); BharatStock terms fetched | P | Recorded; separation rule adopted as project policy. |

**Missing (M):** TrueData historical depth (daily & 5m start); Alpha Vantage
India support; Tick Data India pricing; executed-licence AI clauses for every
provider; per-provider 5m session/timezone conventions; ICE NSE catalogue
confirmation; Zerodha/Upstox official terms.

**Tally:** 28 load-bearing claims checked — Verified 7 (rows 1, 8, 10, 11, 15,
16-quote, 17), Provider claim 9, Unverified/contradicted 8 (incl. row 3
rejected), Analyst interpretation 4, plus 7 Missing items. Full per-provider
statuses with verbatim excerpts: `licensing/licensing_matrix.csv` +
`licensing_quotations.md`.

## §4 Licensing summary (five-status vocabulary only)

No provider currently offers a clean, documented path to "train + deploy +
redistribute" on the evidence fetched. Massive individual = explicit AI ban.
BharatStock = evaluation allowed (Developer+), training needs written Model
Training License, exchange data needs your own NSE/BSE licence. DalalOS =
internal-models language undermined by holding no exchange licence. EODHD /
Alpha Vantage / algoseek / Databento / Tiingo / TrueData = `UNCLEAR` on AI
training (silence is not permission). Tick Data / ICE = negotiated licence
required with AI expressly named. **Recommendation recorded in the package:
acquire nothing until rights are established in writing and legally reviewed.**

## §5 Repository compatibility (summary; detail in schemas doc)

Current engine: bare-ticker symbols (regex rejects `:`), `source ∈
{fictional,historical,simulated}`, epoch-second grid-aligned `ts`, single
`close`, first-wins storage. Dataset A (if ever acquired) conflicts on:
symbol grammar vs Dataset C IDs (design decision UQ-11), provider identity
(provenance sidecar proposed), timestamp anchors/session grids, mutually
inconsistent provider adjustment bases (policy required), and the known
5m→daily resample limitation (ingest daily natively). Replay/V1.6 consumption
needs no change once labelling + mapping decisions are implemented. **Verdict:
compatible in principle after Gate 0–4 work; not ingestible today; B/C paths
untouched.**

## §6 Corrections applied vs the original guide

1. Tiingo AI-ban claim rejected as contradicted by current official terms.
2. Massive adjustment claim corrected (split-only; no dividend adjustment).
3. DalalOS recommendation qualified with the no-exchange-licence caveat.
4. EODHD $399/$2,499 commercial figures downgraded to secondary/unverified.
5. ICE NSE 15-year claim downgraded to Unverified.
6. "Message-Centric Protocol" corrected (Model Context Protocol); unverified
   provider-MCP claims not relied on.
7. Databento "since 2018" refined per timeframe (ticks 2018; daily backfill
   to ≥2010 in progress; L0 16+ years).
8. BharatStock strengthened: cl.28/cl.31 verified verbatim; internal
   evaluation allowance and damages regime recorded.
9. All depths/licences re-expressed with evidence tier + official URL +
   five-status vocabulary; guide's bare "likely permissible" inferences
   replaced by `UNCLEAR`/`REQUIRES_WRITTEN_PERMISSION`.

## §7 What was not done

No provider contacted; nothing purchased; no accounts/API keys/credentials;
no brokerage connection; no data downloaded from any provider; no engine or
B/C code touched; Drive originals untouched. Web evidence was read from
official pages where fetched (see tiers); this report is not legal advice.
