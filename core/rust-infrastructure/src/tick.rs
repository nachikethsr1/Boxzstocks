//! Tick v1 wire type (see data/schemas/tick.schema.json).

use crate::json_min::{escape, Value};

#[derive(Debug, Clone, PartialEq)]
pub struct Tick {
    pub seq: u64,
    pub symbol: String,
    pub ts: u64,
    pub bid: f64,
    pub ask: f64,
    pub last: f64,
    pub volume: f64,
}

impl Tick {
    pub fn mid(&self) -> f64 {
        (self.bid + self.ask) * 0.5
    }

    /// Canonical JSONL encoding emitted by the `validate` subcommand.
    pub fn to_json_line(&self) -> String {
        format!(
            "{{\"seq\":{},\"symbol\":\"{}\",\"ts\":{},\"bid\":{:.6},\"ask\":{:.6},\"last\":{:.6},\"volume\":{:.2}}}",
            self.seq,
            escape(&self.symbol),
            self.ts,
            self.bid,
            self.ask,
            self.last,
            self.volume
        )
    }

    pub fn from_json_value(v: &Value) -> Result<Tick, String> {
        let get_num = |key: &str| -> Result<f64, String> {
            v.get(key)
                .and_then(|x| x.as_f64())
                .ok_or_else(|| format!("missing or non-numeric field '{}'", key))
        };
        let get_u64 = |key: &str| -> Result<u64, String> {
            v.get(key)
                .and_then(|x| x.as_u64())
                .ok_or_else(|| format!("missing or non-integer field '{}'", key))
        };
        Ok(Tick {
            seq: get_u64("seq")?,
            symbol: v
                .get("symbol")
                .and_then(|x| x.as_str())
                .ok_or_else(|| "missing or non-string field 'symbol'".to_string())?
                .to_string(),
            ts: get_u64("ts")?,
            bid: get_num("bid")?,
            ask: get_num("ask")?,
            last: get_num("last")?,
            volume: get_num("volume")?,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::json_min::parse;

    #[test]
    fn json_roundtrip() {
        let line = r#"{"seq":7,"symbol":"ACME","ts":1700000000,"bid":101.2,"ask":101.5,"last":101.35,"volume":1200}"#;
        let tick = Tick::from_json_value(&parse(line).unwrap()).unwrap();
        assert_eq!(tick.seq, 7);
        assert_eq!(tick.symbol, "ACME");
        let reparsed = Tick::from_json_value(&parse(&tick.to_json_line()).unwrap()).unwrap();
        assert_eq!(reparsed.symbol, "ACME");
        assert!((reparsed.mid() - tick.mid()).abs() < 1e-6);
    }
}
