# Known limitations

## Dataset B
- Not statistically realistic or calibrated. Do not use it to estimate profitability or train a model meant for real markets.
- Segment noise is standardised, so segment mean and standard deviation are exact and paths are somewhat constrained.
- The scenario pattern starts after a 60-session warm-up; longer indicator lookbacks will not be filled.
- Five-minute bars cover 3 sessions per scenario, not all 120. Daily bars equal their aggregation on those days.
- Events exist only for the observation-family and trading-halt scenarios. No order book depth, no cross-instrument correlation.
- Fictional calendar (weekdays, 10:00-16:00 UTC) starting 2001-01-01.
- Expected behaviours are specifications. No engine was run against them.
- Byte-identical regeneration was checked with numpy 2.5.4 in one environment; other versions may differ.

## Dataset C
- Small research budget; mostly search excerpts, not full documents (see DATA_PROVENANCE.md).
- Pending: Wipro, BSE SENSEX, S&P 500 ticker, Reliance bonus, Nasdaq 2027 calendar.
- US sector, industry and ISIN are blank. Indian sector is the NSE list's industry label; industry is blank.
- Listing status is as of each source document date, some from 2020-2022.
- Corporate events are a sample, not a history. Do not infer "no event" from absence.
- Calendars are 2027 only; open days are derived and exchanges can change them.
- No licence or terms review was completed. Obtain one before commercial use or redistribution.
