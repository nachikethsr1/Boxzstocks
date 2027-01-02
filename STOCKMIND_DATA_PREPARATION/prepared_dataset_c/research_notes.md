# Dataset C research notes (accessed 2027-01-02)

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
