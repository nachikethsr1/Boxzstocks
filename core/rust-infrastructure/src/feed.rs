//! Deterministic *fictional* market-data generator.
//!
//! Symbols are invented companies; prices follow a seeded geometric random
//! walk with regime-switching per-tick volatility. Output conforms to Tick
//! v1 and passes `validate` by construction. This data is for research and
//! simulation only — it is not real market data and must never be presented
//! as such.

use crate::tick::Tick;

pub const DEFAULT_SYMBOLS: [&str; 6] = ["ACME", "NOVQ", "HELX", "ORBL", "PINE", "ZETA"];
pub const BASE_TS: u64 = 1_700_000_000;

/// xorshift64* PRNG — small, fast, deterministic across platforms.
pub struct Rng(u64);

impl Rng {
    pub fn new(seed: u64) -> Rng {
        // Avoid the all-zero fixed point.
        Rng(seed.wrapping_add(0x9E37_79B9_7F4A_7C15))
    }

    pub fn next_u64(&mut self) -> u64 {
        let mut x = self.0;
        x ^= x >> 12;
        x ^= x << 25;
        x ^= x >> 27;
        self.0 = x;
        x.wrapping_mul(0x2545_F491_4F6C_DD1D)
    }

    /// Uniform in [0, 1).
    pub fn uniform(&mut self) -> f64 {
        // Top 53 bits -> f64 mantissa.
        (self.next_u64() >> 11) as f64 / (1u64 << 53) as f64
    }

    /// Standard normal via Box–Muller.
    pub fn gaussian(&mut self) -> f64 {
        let u1 = self.uniform().max(1e-12);
        let u2 = self.uniform();
        (-2.0 * u1.ln()).sqrt() * (2.0 * std::f64::consts::PI * u2).cos()
    }
}

struct SymbolState {
    symbol: String,
    price: f64,
    sigma: f64, // per-tick log-return stddev for the current regime
    drift: f64, // per-tick log-return drift
    ticks_in_regime: u32,
}

pub struct FeedGenerator {
    rng: Rng,
    symbols: Vec<SymbolState>,
    seq: u64,
}

const REGIME_TICKS: u32 = 250;
const SIGMAS: [f64; 3] = [0.0008, 0.0018, 0.0040];

/// Paired (sigma, drift): quiet regimes trend firmly, wild regimes drift less.
fn pick_regime(rng: &mut Rng) -> (f64, f64) {
    let sigma = SIGMAS[(rng.next_u64() % 3) as usize];
    let scale = match sigma {
        0.0008 => 0.0012,
        0.0018 => 0.0006,
        _ => 0.0002,
    };
    let sign = match rng.next_u64() % 3 {
        0 => -1.0,
        1 => 0.0,
        _ => 1.0,
    };
    (sigma, sign * scale * (0.5 + rng.uniform() * 0.5))
}

impl FeedGenerator {
    pub fn new(seed: u64, symbols: &[String]) -> FeedGenerator {
        let mut rng = Rng::new(seed);
        let base_prices = [142.5f64, 38.2, 265.0, 83.7, 57.9, 119.3];
        let mut states = Vec::new();
        for (i, symbol) in symbols.iter().enumerate() {
            let (sigma, drift) = pick_regime(&mut rng);
            states.push(SymbolState {
                symbol: symbol.clone(),
                price: base_prices.get(i).copied().unwrap_or(100.0),
                sigma,
                drift,
                ticks_in_regime: 0,
            });
        }
        FeedGenerator {
            rng,
            symbols: states,
            seq: 0,
        }
    }

    pub fn with_defaults(seed: u64) -> FeedGenerator {
        let symbols: Vec<String> = DEFAULT_SYMBOLS.iter().map(|s| s.to_string()).collect();
        FeedGenerator::new(seed, &symbols)
    }

    pub fn symbols(&self) -> Vec<String> {
        self.symbols.iter().map(|s| s.symbol.clone()).collect()
    }

    pub fn next_tick(&mut self) -> Tick {
        self.seq += 1;
        let idx = ((self.seq - 1) as usize) % self.symbols.len();
        let rng = &mut self.rng;
        let st = &mut self.symbols[idx];

        if st.ticks_in_regime >= REGIME_TICKS {
            let (sigma, drift) = pick_regime(rng);
            st.sigma = sigma;
            st.drift = drift;
            st.ticks_in_regime = 0;
        }
        st.ticks_in_regime += 1;
        let log_ret = st.drift + st.sigma * rng.gaussian();
        st.price *= log_ret.exp();
        if st.price < 1.0 {
            st.price = 1.0;
        }

        let spread_bps = 2.0 + rng.uniform() * 6.0;
        let half = st.price * spread_bps * 1e-4 * 0.5;
        let bid = st.price - half;
        let ask = st.price + half;
        // Last trade somewhere inside the spread (never outside it).
        let last = bid + rng.uniform() * (ask - bid);
        let volume = 100.0 + rng.uniform() * 5000.0 * (1.0 + st.sigma * 100.0);

        Tick {
            seq: self.seq,
            symbol: st.symbol.clone(),
            ts: BASE_TS + self.seq,
            bid,
            ask,
            last,
            volume,
        }
    }

    pub fn generate(&mut self, count: u64) -> Vec<Tick> {
        let mut out = Vec::with_capacity(count as usize);
        for _ in 0..count {
            out.push(self.next_tick());
        }
        out
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::validate::Validator;

    #[test]
    fn generated_ticks_pass_validation() {
        let mut gen = FeedGenerator::with_defaults(42);
        let ticks = gen.generate(600);
        let mut v = Validator::new();
        for t in &ticks {
            v.validate_tick(t).expect("generated tick must validate");
        }
        assert_eq!(v.accepted(), 0); // validate_tick bypasses counters by design
    }

    #[test]
    fn deterministic_for_seed() {
        let a = FeedGenerator::with_defaults(7).generate(50);
        let b = FeedGenerator::with_defaults(7).generate(50);
        assert_eq!(a, b);
        let c = FeedGenerator::with_defaults(8).generate(50);
        assert_ne!(a, c);
    }

    #[test]
    fn prices_stay_positive() {
        let ticks = FeedGenerator::with_defaults(123).generate(5000);
        assert!(ticks.iter().all(|t| t.bid > 0.0 && t.ask >= t.bid && t.last > 0.0));
    }
}
