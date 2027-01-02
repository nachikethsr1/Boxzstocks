# V1.9 Stage 4 — Multi-Provider Conflicts

**Classification: SYNTHETIC VALIDATION.** Synthetic Providers A/B via the
mock adapter (`historical_data/adapters.py`). Scenarios S4.1–S4.4, tests in
`tests/v19/test_stage4_conflicts.py`. No paid providers, no accounts.

## What was verified

| Scenario | Check | Result |
|---|---|---|
| S4.1 | Identical records from A and B | PASS — both provenances retained; deterministic resolution; nothing hidden |
| S4.2 | Conflicting close/volume/timestamp with explicit `provider_priority` | PASS — 5 priority replacements logged; lower-priority downgrade refused |
| S4.3 | Duplicate delivery + late correction | PASS |
| S4.4 | Unresolved conflict (no priority configured) | PASS — quarantined, never silently first-wins |

## Defects found and fixed

- **D6 (implicit first-wins):** Pre-fix, `CandleStore` used `INSERT OR IGNORE`
  (`data/store.py`), so the first provider to arrive silently won and the
  conflict vanished. The pipeline now supports an **explicit, configurable
  opt-in `provider_priority`**: a higher-priority provider's bar supersedes via
  the additive `replace_candle`, every supersession is written to the
  `conflict_resolutions` provenance table, and a lower-priority delivery can
  never downgrade a stored bar (S4.2: 5 replacements, downgrade refused).
  Default behaviour with no priority configured: conflict → quarantine.

## Provenance invariants (verified by stored-record inspection)

- Every record retains provider, original instrument ID, source reference,
  retrieval timestamp, original timestamp, adjustment status, dataset
  classification, and licensing status — before and after conflict resolution.
- Instrument mapping never merges two exchanges into one instrument; original
  provider identifiers are preserved on the stored record.
- Every resolution (supersede, refuse, quarantine) is logged in
  `conflict_resolutions` — there is no silent path.

## Exact numbers

- S4.2 priority replacements: expected 5, actual 5.
- Conflict matrix covered: identical, different close, different volume,
  different timestamp, different adjustment basis (`ADJUSTMENT_BASIS_MIX`,
  Stage 1), different exchange mapping, duplicate delivery, late correction
  (shifted +86400s in fixture to land in a distinct slot).

## Known limitations

- Priority is a static per-run configuration; there is no per-instrument or
  time-varying priority policy (deliberate — deterministic and auditable).
- `CandleStore` first-wins remains the storage primitive for the unconfigured
  path; the *pipeline* layer above it is what guarantees no silent hiding.
