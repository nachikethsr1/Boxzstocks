# Integration guide for the coding agent

The STOCKMIND source, SQLite schema and CandleStore were not available. Names below describe roles. **Inspect the code and map to it before writing an importer. Do not assume table or MCP tool names.**

## 1. Order of work
1. Run both validators. Abort on any failure.
2. Read CandleStore's natural key, duplicate policy, timestamp convention (bar open or close) and instrument-ID format.
3. Import into a scratch copy of the SQLite database first.

## 2. Routing
| File | Destination |
|---|---|
| synthetic_daily/5m_ohlcv, observation_events | synthetic provider only |
| synthetic_corporate_events | synthetic corporate-event store, never the real one |
| data_quality_cases | validator tests only, injected into a throwaway store |
| definitions, expected_behaviour, regimes | evaluation harness only |
| instruments, companies, exchanges | instrument registry |
| corporate_events (C) | its own table, separate from candles |
| trading_calendars | exchange calendar |
| data_sources, source manifest | provenance store |

Dataset A (real history) stays separate. Reject any import where a SYN: id reaches a non-synthetic provider, or synthetic_flag is not true in Dataset B.

## 3. Leakage rules
- Pass the engine only the columns in `model_input_columns` from the manifest. market_regime, scenario_id and data_quality are answer keys, even though the first two sit in the OHLCV files as requested.
- A daily bar becomes visible at 16:00Z of its date, not at its 00:00Z timestamp. A 5m bar becomes visible at timestamp + 5 minutes.
- Replay events in file order (receive_timestamp). Never sort by event_timestamp before the engine sees them.

## 4. Idempotent import
Recommended keys, unless CandleStore already defines them:
- candles: (provider, instrument_id, timeframe, timestamp)
- events: (provider, event_id). A repeat is a no-op
- registry: instrument_id; companies: company_id; real events: event_id; calendar: (exchange_code, session_date)

Identical row: skip and count. Same key, different values: do not overwrite silently; quarantine and report. Every import writes a batch record: file SHA-256, row counts accepted/skipped/rejected, reasons.

## 5. Provenance and status
Store verification_status, source URL and access date on each record. A SOURCE_PENDING record must never overwrite a verified one, and should show as unconfirmed in REST/MCP/dashboard output. Blank means unknown; do not default it. Dataset C updates should only fill or change a field when the new record is at least as well evidenced.

## 6. Symbols
Resolve by (exchange_code, symbol), never symbol alone. Add alias BRK-B for BRK.B, and FB as a historical alias of META valid before 2022-06-09. Index instruments are not tradable equities.

## 7. Calendars and time
Convert local times with the IANA zone (handles US daylight saving). Calendar covers 2027 only: outside it, return "unknown", not "closed" or "open". India's 29 October 2027 special session has no times yet. The Indian closing auction is not modelled.

## 8. Corporate actions and price adjustment
Before applying any split or bonus from Dataset C, check whether Dataset A prices are already adjusted. Applying it twice corrupts history. Apply only where effective_date is set, and treat SCHEDULED_PER_SOURCE as needing confirmation.

## 9. Harness
For each scenario: load warm-up bars (indices 0-59; daily bars are the history), replay causally, then assert the `must` properties. The behaviour codes are specifications; map each to a concrete engine assertion. For event scenarios, load the focus day from events. For quality cases, assert `expected_validation_result`, adapting SKIP_OR_REJECT_DUPLICATE to CandleStore's rule. Failed validations are reported, never dropped.
