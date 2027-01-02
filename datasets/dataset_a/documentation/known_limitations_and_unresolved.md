# Dataset A — Known Limitations & Unresolved Questions

## Known limitations of this package

1. **Research-only.** The Drive original and everything derived from it here
   contain zero market records. Any statement about depth, adjustment or API
   behaviour is a *claim about a provider catalogue*, at the evidence tier
   recorded in the matrices — never an observation of data.
2. **Mixed evidence tiers.** BharatStock, DalalOS, EODHD (pricing), Databento
   (pricing), Massive (business/pricing) and Tiingo (terms head + §1.6) were
   read on official pages. Alpha Vantage, algoseek, TrueData, Tick Data and
   ICE rest on official-page snippets; Zerodha/Upstox on secondary sources
   only. Snippet-tier rows must be re-verified against full documents before
   reliance.
3. **The original guide has no bibliography.** Its inline `[n]` citations
   cannot be resolved to a reference list from the Drive file. Where the
   guide was the only source, claims are classified `GUIDE_CLAIM_ONLY` /
   Unverified rather than silently promoted.
4. **Guide legal commentary is secondary.** EU AI Act figures, the
   Thomson Reuters v. Ross discussion, and Opendatabay/CSIMarket AI-licence
   examples in the guide come from law-firm/marketing blogs. They were not
   re-verified against primary legal sources in this audit (UQ-12).
5. **Pricing is volatile and partially unverified** (EODHD commercial tiers
   secondary; BharatStock limit conflict; Tick Data/ICE sales-quoted). No
   price in the matrices is a procurement recommendation.
6. **No provider was contacted.** Every `REQUIRES_WRITTEN_PERMISSION` status
   assumes a permission path exists; willingness, price and scope are unknown.
7. **Engine contract summary** in `schemas/field_mapping_and_contract.md`
   reflects the code as audited in `4fe806f`; re-inspect before implementing
   Gate 2–6 adapter work.

## Unresolved questions (owner: project owner / legal reviewer)

| ID | Question | Why it blocks |
|---|---|---|
| UQ-01 | EODHD: exact commercial licence scope and price (Internal/Enterprise)? Does any tier explicitly permit ML training + model deployment? | $399/$2,499 figures are secondary-only; personal terms don't name training. |
| UQ-02 | Massive Stocks Business ($2,499/mo): do its terms permit AI/ML training or only redistribution/display? | Individual-plan ban is explicit; business-page text fetched is silent on AI. |
| UQ-03 | BharatStock: resolve daily-limit conflict (pricing page vs reference page); confirm ₹ plan prices at checkout; re-verify cl.11 retention verbatim. | Conflicting official numbers; retention excerpt is prior-session fetch. |
| UQ-04 | Tiingo: does the full current Terms of Use contain an AI-training clause beyond the fetched head + §1.6? What exactly may Power-plan users persist? | Guide claim was contradicted; remaining chunks unread in this audit. |
| UQ-05 | Alpha Vantage: obtain full ToS directly; confirm NSE/BSE (India) coverage and intraday depth start. | Direct fetch failed; all rows currently snippet/secondary tier. |
| UQ-06 | TrueData: documented historical depth (daily & 5m start)? Does the Gaming/Virtual/Simulation bar cover offline model training/research, or only trading-simulation products? What approvals exist? | Depth Missing; interpretation affects the entire India 5m option besides Tick Data. |
| UQ-07 | DalalOS: "models for your team" internal-use language vs the vendor holding no NSE/BSE licence — what upstream rights, if any, support training on their EOD feed? | The allowance may exceed the vendor's own rights; legal review required. |
| UQ-08 | Tick Data: India whole-market pricing and an explicit AI-training clause in the executed licence? ICE: confirm NSE coverage/depth from official catalogue. | Both are sales-only; ICE NSE claim currently Unverified. |
| UQ-09 | Zerodha/Upstox: official terms + documented depths. | Unfetched; currently secondary-only rows. |
| UQ-10 | algoseek dataset count (35 vs 39); written AI-training confirmations from algoseek and Databento sales. | Internal inconsistencies; no explicit grant fetched from either. |
| UQ-11 | Design decisions: engine symbol grammar extension (§2.1), source-enum treatment (§2.2), daily-ts anchor + session grids (§2.3), canonical adjusted-series policy (§2.4). | Blocks any adapter implementation (Gates 2–4). |
| UQ-12 | Verify guide's legal-background claims (EU AI Act €15M/3%, California transparency act, Thomson Reuters v. Ross, Opendatabay/CSIMarket AI licences) against primary sources if they are ever relied on. | Currently blog-tier; must not be cited as legal findings. |
