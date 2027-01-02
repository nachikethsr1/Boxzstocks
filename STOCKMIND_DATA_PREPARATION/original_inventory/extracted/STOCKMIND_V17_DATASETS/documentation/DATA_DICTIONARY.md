# Data dictionary

Timestamps in Dataset B are UTC ISO 8601 (`YYYY-MM-DDTHH:MM:SS.sssZ`). Dates in Dataset C are `YYYY-MM-DD`; calendar times are exchange-local.

## synthetic_5m_ohlcv.csv

| Column | Meaning |
|---|---|
| instrument_id | Stable key. Synthetic: SYN:XSYN:Fnnnn. Real: EQ|IDX:venue:symbol |
| timestamp | Bar OPEN time (5m). Daily bars use 00:00Z of the session date and are only complete at 16:00Z |
| open | First price |
| high | Highest price |
| low | Lowest price |
| close | Last price |
| volume | Units traded |
| timeframe | 1d or 5m |
| scenario_id | Evaluation metadata only |
| market_regime | Evaluation label only, assigned with hindsight |
| data_source | SYNTHETIC_STOCKMIND_GEN_1 |
| synthetic_flag | Always true |

## synthetic_corporate_events.csv

| Column | Meaning |
|---|---|
| event_id | EV-scenario-sequence (events) / CE-nnn or SCE- (corporate) |
| instrument_id | Stable key. Synthetic: SYN:XSYN:Fnnnn. Real: EQ|IDX:venue:symbol |
| event_type | TRADE, QUOTE, MARKET_OPEN, MARKET_CLOSE, HALT, RESUME, or corporate action type |
| event_timestamp | When it happened |
| description | Description |
| simulated_adjustment | Simulated adjustment |
| scenario_id | Evaluation metadata only |
| synthetic_flag | Always true |

## synthetic_daily_ohlcv.csv

| Column | Meaning |
|---|---|
| instrument_id | Stable key. Synthetic: SYN:XSYN:Fnnnn. Real: EQ|IDX:venue:symbol |
| timestamp | Bar OPEN time (5m). Daily bars use 00:00Z of the session date and are only complete at 16:00Z |
| open | First price |
| high | Highest price |
| low | Lowest price |
| close | Last price |
| volume | Units traded |
| timeframe | 1d or 5m |
| scenario_id | Evaluation metadata only |
| market_regime | Evaluation label only, assigned with hindsight |
| data_source | SYNTHETIC_STOCKMIND_GEN_1 |
| synthetic_flag | Always true |

## synthetic_data_quality_cases.csv

| Column | Meaning |
|---|---|
| case_id | Case id |
| issue_type | Issue type |
| instrument_id | Stable key. Synthetic: SYN:XSYN:Fnnnn. Real: EQ|IDX:venue:symbol |
| timestamp | Bar OPEN time (5m). Daily bars use 00:00Z of the session date and are only complete at 16:00Z |
| expected_validation_result | REJECT, ACCEPT_WITH_FLAG, FLAG_GAP, SKIP_OR_REJECT_DUPLICATE, NORMALISE_THEN_DEDUPLICATE |
| description | Description |
| scenario_id | Evaluation metadata only |
| synthetic_flag | Always true |
| open | First price |
| high | Highest price |
| low | Lowest price |
| close | Last price |
| volume | Units traded |
| timeframe | 1d or 5m |
| injection_action | ADD the row, or REMOVE the targeted bar(s) (4 bars for TIMESTAMP_GAP) |

## synthetic_market_regimes.csv

| Column | Meaning |
|---|---|
| scenario_id | Evaluation metadata only |
| instrument_id | Stable key. Synthetic: SYN:XSYN:Fnnnn. Real: EQ|IDX:venue:symbol |
| start_timestamp | Start timestamp |
| end_timestamp | End timestamp |
| regime_label | Regime label |
| volatility_label | Volatility label |
| trend_label | Trend label |
| synthetic_flag | Always true |

## synthetic_observation_events.csv

| Column | Meaning |
|---|---|
| event_id | EV-scenario-sequence (events) / CE-nnn or SCE- (corporate) |
| instrument_id | Stable key. Synthetic: SYN:XSYN:Fnnnn. Real: EQ|IDX:venue:symbol |
| event_timestamp | When it happened |
| receive_timestamp | When the consumer saw it; files are sorted on this |
| event_type | TRADE, QUOTE, MARKET_OPEN, MARKET_CLOSE, HALT, RESUME, or corporate action type |
| last_trade_price | Last trade price |
| bid_price | Bid price |
| ask_price | Ask price |
| trade_volume | Trade volume |
| spread | ask - bid |
| scenario_id | Evaluation metadata only |
| data_quality | Answer key: OK, DELAYED, OUT_OF_ORDER, DUPLICATE, STALE, OUTSIDE_SESSION |
| synthetic_flag | Always true |

## companies.csv

| Column | Meaning |
|---|---|
| company_id | Company id |
| legal_company_name | Legal company name |
| common_name | Common name |
| country | Country |
| headquarters_country | Headquarters country |
| sector | Sector |
| industry | Industry |
| official_website | Official website |
| investor_relations_url | Investor relations url |
| official_source_url | Source for a verified record; blank if pending |
| verification_status | VERIFIED_METADATA, SOURCE_PENDING or UNVERIFIED |
| last_verified_at | Last verified at |
| sec_cik | Sec cik |
| pending_fields | Blank or unconfirmed fields |

## corporate_events.csv

| Column | Meaning |
|---|---|
| event_id | EV-scenario-sequence (events) / CE-nnn or SCE- (corporate) |
| instrument_id | Stable key. Synthetic: SYN:XSYN:Fnnnn. Real: EQ|IDX:venue:symbol |
| company_id | Company id |
| event_type | TRADE, QUOTE, MARKET_OPEN, MARKET_CLOSE, HALT, RESUME, or corporate action type |
| announcement_date | Announcement date |
| effective_date | First split/bonus-adjusted trading day, or completion date |
| event_description | Event description |
| official_source_url | Source for a verified record; blank if pending |
| verification_status | VERIFIED_METADATA, SOURCE_PENDING or UNVERIFIED |
| last_verified_at | Last verified at |
| record_date | Record date |
| payment_date | Payment date |
| event_state | COMPLETED (a source shows it happened), SCHEDULED_PER_SOURCE, ANNOUNCED |
| reference_url | Any source consulted, including secondary |
| date_notes | Date notes |

## data_sources.csv

| Column | Meaning |
|---|---|
| source_id | Source id |
| provider_name | Provider name |
| source_type | Source type |
| official_url | Official url |
| coverage | Coverage |
| geographic_scope | Geographic scope |
| data_categories | Data categories |
| access_date | Access date |
| licensing_notes | Licensing notes |
| commercial_use_status | REVIEW_REQUIRED or LICENCE_REQUIRED_FOR_INDEX_DATA; none is cleared for commercial use |
| verification_status | VERIFIED_METADATA, SOURCE_PENDING or UNVERIFIED |
| access_type | Access type |

## exchanges.csv

| Column | Meaning |
|---|---|
| exchange_code | Exchange code |
| exchange_name | Exchange name |
| country | Country |
| currency | Currency |
| IANA_timezone | Iana timezone |
| trading_calendar_source | Trading calendar source |
| official_website | Official website |
| verification_status | VERIFIED_METADATA, SOURCE_PENDING or UNVERIFIED |
| evidence_url | Evidence url |
| notes | Notes |

## instruments.csv

| Column | Meaning |
|---|---|
| instrument_id | Stable key. Synthetic: SYN:XSYN:Fnnnn. Real: EQ|IDX:venue:symbol |
| symbol | Symbol |
| company_name | Company name |
| exchange_code | Exchange code |
| exchange_name | Exchange name |
| country | Country |
| currency | Currency |
| asset_type | Asset type |
| sector | Sector |
| industry | Industry |
| isin_if_applicable | Isin if applicable |
| listing_status | Listing status |
| primary_source_url | Primary source url |
| secondary_source_url | Secondary source url |
| verification_status | VERIFIED_METADATA, SOURCE_PENDING or UNVERIFIED |
| last_verified_at | Last verified at |
| company_id | Company id |
| source_document_date | listing_status holds as of this document date |
| derived_fields | Filled by convention from the listing venue, not quoted from a source |
| pending_fields | Blank or unconfirmed fields |
| notes | Notes |

## trading_calendars.csv

| Column | Meaning |
|---|---|
| exchange_code | Exchange code |
| session_date | Session date |
| session_status | SCHEDULED_OPEN, EARLY_CLOSE, HOLIDAY, HOLIDAY_SPECIAL_SESSION_TBA, WEEKEND |
| market_open_local | Market open local |
| market_close_local | Market close local |
| timezone | Timezone |
| holiday_name | Holiday name |
| official_source_url | Source for a verified record; blank if pending |
| verification_status | VERIFIED_METADATA, SOURCE_PENDING or UNVERIFIED |
| basis | How a calendar row was established |
| reference_url | Any source consulted, including secondary |
| hours_source_url | Hours source url |

## JSON files
- synthetic_scenario_definitions.json: parameters, seed, difficulty and executable `validation_criteria` {metric, args, op, value}.
- synthetic_expected_behaviour.json: `must` / `must_not` system properties per scenario. No trade outcome is prescribed.
- synthetic_generation_manifest.json: seeds, counts, hashes, model_input_columns, evaluation_only_columns.
