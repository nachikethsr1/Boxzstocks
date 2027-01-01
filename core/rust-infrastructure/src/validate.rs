//! Stateful Tick v1 validation.
//!
//! Rules enforced (mirror of data/schemas/tick.schema.json plus stream
//! integrity): finite positive prices, bid <= ask, non-negative volume,
//! symbol charset/length, globally increasing `seq`, and non-decreasing
//! per-symbol timestamps. Errors are structured and carry context so the
//! pipeline can quarantine bad records instead of crashing.

use crate::json_min;
use crate::tick::Tick;
use std::collections::HashMap;
use std::fmt;

#[derive(Debug, Clone, PartialEq)]
pub enum ValidationError {
    Parse(String),
    BadSymbol(String),
    NonFinite(&'static str),
    NonPositive(&'static str, f64),
    NegativeVolume(f64),
    CrossedMarket { bid: f64, ask: f64 },
    LastOutsideSpread { last: f64, bid: f64, ask: f64 },
    SeqNotIncreasing { prev: u64, got: u64 },
    TsDecreasing { symbol: String, prev: u64, got: u64 },
}

impl fmt::Display for ValidationError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            ValidationError::Parse(m) => write!(f, "parse error: {}", m),
            ValidationError::BadSymbol(s) => write!(f, "invalid symbol '{}'", s),
            ValidationError::NonFinite(field) => write!(f, "field '{}' is not finite", field),
            ValidationError::NonPositive(field, v) => {
                write!(f, "field '{}' must be > 0, got {}", field, v)
            }
            ValidationError::NegativeVolume(v) => write!(f, "volume must be >= 0, got {}", v),
            ValidationError::CrossedMarket { bid, ask } => {
                write!(f, "crossed market: bid {} > ask {}", bid, ask)
            }
            ValidationError::LastOutsideSpread { last, bid, ask } => {
                write!(f, "last {} outside [bid {}, ask {}]", last, bid, ask)
            }
            ValidationError::SeqNotIncreasing { prev, got } => {
                write!(f, "seq not increasing: prev {}, got {}", prev, got)
            }
            ValidationError::TsDecreasing { symbol, prev, got } => write!(
                f,
                "timestamp decreased for {}: prev {}, got {}",
                symbol, prev, got
            ),
        }
    }
}

impl std::error::Error for ValidationError {}

/// Stateful stream validator. Feed lines one at a time; accepted ticks are
/// returned in canonical form, rejected lines as structured errors.
#[derive(Default)]
pub struct Validator {
    last_seq: Option<u64>,
    last_ts_by_symbol: HashMap<String, u64>,
    accepted: u64,
    rejected: u64,
}

pub fn symbol_is_valid(symbol: &str) -> bool {
    !symbol.is_empty()
        && symbol.len() <= 12
        && symbol
            .chars()
            .all(|c| c.is_ascii_uppercase() || c.is_ascii_digit() || c == '.' || c == '-')
        && symbol.chars().next().map(|c| c.is_ascii_alphabetic()).unwrap_or(false)
}

impl Validator {
    pub fn new() -> Validator {
        Validator::default()
    }

    pub fn accepted(&self) -> u64 {
        self.accepted
    }

    pub fn rejected(&self) -> u64 {
        self.rejected
    }

    /// Validate one raw JSONL line. Blank lines are ignored (Ok(None)).
    pub fn validate_line(&mut self, line: &str) -> Result<Option<Tick>, ValidationError> {
        let trimmed = line.trim();
        if trimmed.is_empty() {
            return Ok(None);
        }
        match self.validate_inner(trimmed) {
            Ok(tick) => {
                self.accepted += 1;
                Ok(Some(tick))
            }
            Err(e) => {
                self.rejected += 1;
                Err(e)
            }
        }
    }

    fn validate_inner(&mut self, line: &str) -> Result<Tick, ValidationError> {
        let value = json_min::parse(line).map_err(ValidationError::Parse)?;
        let tick = Tick::from_json_value(&value).map_err(ValidationError::Parse)?;
        self.validate_tick(&tick)?;
        Ok(tick)
    }

    pub fn validate_tick(&mut self, tick: &Tick) -> Result<(), ValidationError> {
        if !symbol_is_valid(&tick.symbol) {
            return Err(ValidationError::BadSymbol(tick.symbol.clone()));
        }
        for (field, v) in [
            ("bid", tick.bid),
            ("ask", tick.ask),
            ("last", tick.last),
            ("volume", tick.volume),
        ] {
            if !v.is_finite() {
                return Err(ValidationError::NonFinite(field));
            }
        }
        if tick.bid <= 0.0 {
            return Err(ValidationError::NonPositive("bid", tick.bid));
        }
        if tick.ask <= 0.0 {
            return Err(ValidationError::NonPositive("ask", tick.ask));
        }
        if tick.last <= 0.0 {
            return Err(ValidationError::NonPositive("last", tick.last));
        }
        if tick.volume < 0.0 {
            return Err(ValidationError::NegativeVolume(tick.volume));
        }
        if tick.bid > tick.ask {
            return Err(ValidationError::CrossedMarket {
                bid: tick.bid,
                ask: tick.ask,
            });
        }
        // Allow a small tolerance: feeds may round the last trade.
        let tol = tick.ask * 1e-9 + 1e-12;
        if tick.last < tick.bid - tol || tick.last > tick.ask + tol {
            return Err(ValidationError::LastOutsideSpread {
                last: tick.last,
                bid: tick.bid,
                ask: tick.ask,
            });
        }
        if let Some(prev) = self.last_seq {
            if tick.seq <= prev {
                return Err(ValidationError::SeqNotIncreasing { prev, got: tick.seq });
            }
        }
        if let Some(&prev_ts) = self.last_ts_by_symbol.get(&tick.symbol) {
            if tick.ts < prev_ts {
                return Err(ValidationError::TsDecreasing {
                    symbol: tick.symbol.clone(),
                    prev: prev_ts,
                    got: tick.ts,
                });
            }
        }
        self.last_seq = Some(tick.seq);
        self.last_ts_by_symbol.insert(tick.symbol.clone(), tick.ts);
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn line(seq: u64, symbol: &str, ts: u64, bid: f64, ask: f64, last: f64, vol: f64) -> String {
        format!(
            "{{\"seq\":{},\"symbol\":\"{}\",\"ts\":{},\"bid\":{},\"ask\":{},\"last\":{},\"volume\":{}}}",
            seq, symbol, ts, bid, ask, last, vol
        )
    }

    #[test]
    fn accepts_valid_stream() {
        let mut v = Validator::new();
        assert!(v.validate_line(&line(1, "ACME", 100, 10.0, 10.1, 10.05, 5.0)).unwrap().is_some());
        assert!(v.validate_line(&line(2, "ACME", 101, 10.1, 10.2, 10.15, 5.0)).unwrap().is_some());
        assert_eq!(v.accepted(), 2);
        assert_eq!(v.rejected(), 0);
    }

    #[test]
    fn rejects_crossed_market_and_bad_seq() {
        let mut v = Validator::new();
        let e = v.validate_line(&line(1, "ACME", 100, 10.2, 10.1, 10.15, 5.0)).unwrap_err();
        assert!(matches!(e, ValidationError::CrossedMarket { .. }));
        assert!(v.validate_line(&line(1, "ACME", 100, 10.0, 10.1, 10.05, 5.0)).unwrap().is_some());
        let e = v.validate_line(&line(1, "ACME", 101, 10.0, 10.1, 10.05, 5.0)).unwrap_err();
        assert!(matches!(e, ValidationError::SeqNotIncreasing { .. }));
    }

    #[test]
    fn rejects_decreasing_ts_and_bad_symbol_and_nan() {
        let mut v = Validator::new();
        assert!(v.validate_line(&line(1, "ACME", 100, 10.0, 10.1, 10.05, 5.0)).unwrap().is_some());
        let e = v.validate_line(&line(2, "ACME", 99, 10.0, 10.1, 10.05, 5.0)).unwrap_err();
        assert!(matches!(e, ValidationError::TsDecreasing { .. }));
        let e = v.validate_line(&line(3, "acme", 101, 10.0, 10.1, 10.05, 5.0)).unwrap_err();
        assert!(matches!(e, ValidationError::BadSymbol(_)));
        // Exponent overflow parses to +inf, which the validator must reject
        // as non-finite (JSON has no NaN/Infinity literals of its own).
        let overflow = r#"{"seq":4,"symbol":"ACME","ts":102,"bid":1e999,"ask":10.1,"last":10.05,"volume":5.0}"#;
        let e = v.validate_line(overflow).unwrap_err();
        assert!(matches!(e, ValidationError::NonFinite("bid")));
    }

    #[test]
    fn blank_lines_are_ignored() {
        let mut v = Validator::new();
        assert!(v.validate_line("   ").unwrap().is_none());
        assert_eq!(v.accepted(), 0);
        assert_eq!(v.rejected(), 0);
    }
}
