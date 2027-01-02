//! STOCKMIND AI — Rust market-data infrastructure.
//!
//! Responsibilities: fictional feed generation, Tick v1 (JSONL) parsing and
//! validation, sequence/timestamp integrity checks, and structured errors.
//! This crate has no external dependencies so it builds with a stock stable
//! toolchain, offline.

pub mod feed;
pub mod json_min;
pub mod tick;
pub mod validate;

pub use tick::Tick;
pub use validate::{ValidationError, Validator};
