# V1.9 Stage 2 — Corporate Actions & Replay

**Classification: SYNTHETIC VALIDATION.** Synthetic adapter fixtures plus the
real (synthetic-classified) Dataset B files under `prepared_dataset_b/`.
Scenarios S2.1–S2.4 (`historical_data/validation.py`), tests in
`tests/v19/test_stage2_corporate_replay.py` and `tests/v19/test_stage7_e2e.py`.

## What was verified

| Scenario | Check | Result |
|---|---|---|
| S2.1 | Hand-computed adjusted history == engine output | PASS — bar0 `275.000000` exactly matches independent hand computation |
| S2.2 | Point-in-time (as-of) adjustment: no future-action leakage | PASS — as-of bar0 `1000.0` (pre-announcement actions excluded) vs full-history `500.0` |
| S2.3 | Multiple actions (split + dividend + bonus) compose deterministically | PASS |
| S2.4 | Announcement vs effective date handling | PASS — actions gated by `announcement_ts`; Dataset C `announcement_date` parsed |
| S7.x | Symbol-change replay across rename boundary | PASS with documented tolerance (see below) |

## Defects found and fixed

- **D4 (no announcement gating):** Pre-fix, `apply()` used the full event set
  regardless of announcement time, leaking future corporate actions into
  earlier bars. Fixed: `announcement_ts` field + `apply(as_of_ts=...)` gate
  (`not_announced_as_of` audit reason). S2.2 proves the leak is gone:
  as-of bar0 `1000.0` vs naive full-history `500.0`.
- **D3 (duplicate application)** — see Stage 1 report. In replay terms: the
  same action delivered twice no longer double-adjusts history (50.0, not 25.0).

## Replay timeline

- `ReplaySession` (`data/replay.py`) emits bars in event-time order; the
  adjusted history is reproducible bit-for-bit (`emission_hash` deterministic
  across runs — see Stage 8 report, hash `85308cdd…`).
- Announcement-date gating means a replay "as of" date T only sees actions
  announced by T — the auditable raw and adjusted histories diverge exactly
  where they should and nowhere else.

## Symbol changes (documented tolerance)

- `_rename_candidates` in `historical_data/mapping.py` deliberately keeps an
  old provider symbol resolvable after its effective rename date (provider
  backfill tolerance). The V1.9 e2e test initially expected an exception here;
  the test was corrected to assert the documented tolerance, while an
  *expired provider-symbol registration window* still correctly raises. This
  was a test-expectation bug, not a code defect.

## Known limitations

- Dataset B contains exactly 18 corporate events (3 each of 6 types, one per
  instrument); multi-action-per-instrument chains are therefore covered only by
  synthetic fixtures, not by packaged data.
- Rights/dividend factor derivations follow the conventions in
  `historical_data/corporate_actions.py`; non-standard provider factor
  encodings hit the explicit unsupported-format audit path.
