# V1.9 Stage 5 — Late & Out-of-Order Data

**Classification: SYNTHETIC VALIDATION.** Scenarios S5.1–S5.4, tests in
`tests/v19/test_stage5_late_order.py`. Event-time vs receive-time separation
is exercised end-to-end through ingestion → provenance → replay → decisions.

## What was verified

| Scenario | Check | Result |
|---|---|---|
| S5.1 | Chronological delivery baseline | PASS |
| S5.2 | Out-of-order delivery counted per stream | PASS (after D12) |
| S5.3 | Late/stale observation handling | PASS — age 3d with `threshold_bars=3` boundary correctly *not* fresh (strictly-greater semantics) |
| S5.4 | Late bar does not rewrite earlier decisions (prefix invariance) | PASS |

## Defects found and fixed

- **D12 (global out-of-order counter):** Out-of-order events were counted per
  symbol globally, so interleaved streams from different providers/exchanges
  produced false out-of-order counts. Fixed in `historical_data/pipeline.py`:
  counting is keyed per `(provider_symbol, exchange)` stream.
- **D10 (stale decision state):** `decision_engine/observations.py` kept a
  `_last` observation that could regress when late/out-of-order ticks arrived.
  Fixed: `_last` is now monotonic by event time. Interaction with V1.6 decision
  history checked — `record_decision` is INSERT OR IGNORE by deterministic ID,
  so late data cannot silently rewrite an already-recorded decision (S5.4
  prefix invariance: identical prefix decisions before and after late-bar
  insertion).

## Policy (explicit, documented)

- **Event time is truth for ordering; receive time is preserved for audit.**
  Both timestamps are stored on every record.
- **Watermark/late policy:** late bars are accepted into the store (they are
  real observations) but never alter already-emitted decisions; replay is
  deterministic because ordering is by event time, not arrival order.
- **Staleness:** an observation older than the configured threshold
  (`threshold_bars`, strict greater-than) is classified stale, not fresh news.
  Boundary verified: age exactly 3 bars vs threshold 3 → not stale-flagged
  fresh; age 3 days → stale.
- **Corrections are auditable:** a late correction lands as a new record with
  its own provenance; the original remains inspectable. Conflicting late
  values follow the Stage 4 conflict path (quarantine or logged priority
  supersession).

## Replay determinism

- Replaying the same store twice yields identical `emission_hash`
  (property access — see Stage 8). Arrival order perturbations (S5.2 shuffle)
  do not change the emitted sequence.

## Known limitations

- No watermark-based rejection: arbitrarily late data is stored, not dropped.
  Consumers that need freshness guarantees must apply their own staleness
  policy (the pipeline exposes the classification; it does not enforce a
  hard cutoff).
- Future-dated bars beyond the session calendar resolve via timestamp engine
  rules; grossly future timestamps are a data-quality issue surfaced in
  quarantine, not silently accepted as trading bars.
