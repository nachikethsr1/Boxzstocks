# Product Readiness (V1.5 §24)

> **This checklist existing does not make the product compliant.** STOCKMIND
> AI is an educational research/simulation application. Any future public
> product involving securities data, simulated trading displays, financial
> recommendations, or investment services must undergo appropriate legal and
> regulatory review in each relevant jurisdiction before release. Nothing
> here is legal advice.

## Purpose & intended users
- Purpose: reproducible historical financial research and hypothetical
  simulation for education — data quality, causal features, strategy
  backtesting with explicit costs, risk/robustness analytics, honest ML
  evaluation, evidence-based explanations.
- Intended users: learners/researchers studying quantitative methods.
  Not intended for: investment advice, real-money trading, or public
  performance claims.

## Hard boundaries (implemented)
- No brokerage integration, real orders, automated execution, deposits,
  withdrawals, bank connections, or customer-fund handling — anywhere in
  the codebase.
- Virtual portfolio uses fictional balances and simulated fills only,
  labelled SIMULATED.
- No guaranteed-profit or future-performance claims; historical/simulated
  results are labelled as such on every surface.
- No personalised investment advice; the analyst explains stored evidence
  and refuses to invent numbers.

## Data rights checklist
- [x] Provider capability registry with licensing/attribution fields.
- [x] Licensed real-market provider: **not configured** — requires a paid
      agreement, redistribution-terms review, and legal sign-off.
- [x] User CSVs recorded by file SHA-256; user asserts rights (documented
      as user responsibility, unverifiable by the system).
- [x] Synthetic/fictional data labelled end-to-end (source/quality).
- [ ] Exchange calendar licensing (needed for session-accurate daily
      quality/coverage) — unresolved, hence `unverified` daily coverage.
- [ ] Corporate-action adjustment policy from a licensed source.

## Security checklist
- [x] No secrets committed; no code path reads provider credentials.
- [x] Env-var configuration for DB/registry paths (MCP server).
- [x] Input validation on all REST/MCP parameters; structured errors
      without stack traces or secrets.
- [x] MCP strictly read-only; no arbitrary SQL surface; bounded results.
- [x] Append-only experiment/backtest records; deterministic IDs.
- [x] Local SQLite only; no network calls in the research engine.
- [ ] Dependency audit automation (CI currently builds/tests; add an
      audit step before any public release).
- [ ] Authentication/access control — not applicable to a local single-user
      tool; REQUIRED before any hosted/multi-user deployment.

## Privacy checklist
- [x] No user accounts, no personal data collected, no telemetry.
- [x] No credentials, account numbers, or financial data handled.
- [ ] Privacy policy + data-retention schedule — required before any
      hosted deployment with users.

## Regulatory review checklist (before any public release)
- [ ] Jurisdiction-by-jurisdiction advice on financial-services regulation
      (e.g. investment advice/promotion rules, simulation display rules).
- [ ] Market-data redistribution licence review (display vs derived data).
- [ ] Advertising/performance-claim rules for any backtest display.
- [ ] Accessibility and consumer-protection review for the dashboard.

## Third-party dependencies
Python (numpy, torch CPU in dev/CI, mcp), TypeScript (react/vite) — see
`requirements` files and `package.json`. All are permissively licensed;
verify versions at release time. No vendor market-data SDK is bundled.

## Operational risks & limitations
- Synthetic-data results do not transfer to real markets (generator
  excursions documented in V1.4_EVALUATION §20).
- Single-machine SQLite; no HA, backup, or multi-tenancy.
- Backtests are educational simulations with fractional shares and a
  simplified execution model — not executable strategies.
- Rust crate is CI-verified only (no local toolchain in the dev sandbox).
