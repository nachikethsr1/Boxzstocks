//! stockmind-infra CLI.
//!
//! Subcommands:
//!   generate [--ticks N] [--seed S] [--symbols A,B,C]   fictional Tick v1 JSONL to stdout
//!   validate [FILE|-]                                  validated ticks to stdout, errors+summary to stderr
//!   check    [FILE|-]                                  stream statistics as JSON to stdout
//!
//! Exit codes: 0 = success, 1 = usage/IO error, 2 = validation rejected > 0 lines.

use stockmind_infra::feed::FeedGenerator;
use stockmind_infra::json_min::escape;
use stockmind_infra::validate::{symbol_is_valid, Validator};
use std::collections::BTreeMap;
use std::io::{self, Read};
use std::process::exit;

fn usage() -> ! {
    eprintln!(
        "usage:\n  stockmind-infra generate [--ticks N] [--seed S] [--symbols A,B,C]\n  stockmind-infra validate [FILE|-]\n  stockmind-infra check [FILE|-]"
    );
    exit(1);
}

fn opt_value(args: &[String], name: &str) -> Option<String> {
    let mut i = 0;
    while i < args.len() {
        if args[i] == name {
            return args.get(i + 1).cloned();
        }
        if let Some(v) = args[i].strip_prefix(&format!("{}=", name)) {
            return Some(v.to_string());
        }
        i += 1;
    }
    None
}

fn read_input(path: Option<&String>) -> String {
    match path {
        None => {
            let mut buf = String::new();
            io::stdin()
                .read_to_string(&mut buf)
                .unwrap_or_else(|e| {
                    eprintln!("failed to read stdin: {}", e);
                    exit(1);
                });
            buf
        }
        Some(p) if p == "-" => {
            let mut buf = String::new();
            io::stdin()
                .read_to_string(&mut buf)
                .unwrap_or_else(|e| {
                    eprintln!("failed to read stdin: {}", e);
                    exit(1);
                });
            buf
        }
        Some(p) => std::fs::read_to_string(p).unwrap_or_else(|e| {
            eprintln!("failed to read '{}': {}", p, e);
            exit(1);
        }),
    }
}

fn positional_arg(args: &[String]) -> Option<String> {
    args.iter().find(|a| !a.starts_with('-')).cloned()
}

fn cmd_generate(args: &[String]) {
    let ticks: u64 = opt_value(args, "--ticks")
        .and_then(|v| v.parse().ok())
        .unwrap_or(1000);
    let seed: u64 = opt_value(args, "--seed")
        .and_then(|v| v.parse().ok())
        .unwrap_or(42);
    let mut gen = match opt_value(args, "--symbols") {
        Some(list) => {
            let symbols: Vec<String> = list
                .split(',')
                .map(|s| s.trim().to_string())
                .filter(|s| !s.is_empty())
                .collect();
            if symbols.is_empty() || !symbols.iter().all(|s| symbol_is_valid(s)) {
                eprintln!("--symbols must be a comma list of valid symbols (1-12 chars, A-Z0-9.-)");
                exit(1);
            }
            FeedGenerator::new(seed, &symbols)
        }
        None => FeedGenerator::with_defaults(seed),
    };
    for tick in gen.generate(ticks) {
        println!("{}", tick.to_json_line());
    }
}

fn cmd_validate(args: &[String]) {
    let path = positional_arg(args);
    let input = read_input(path.as_ref());
    let mut validator = Validator::new();
    for (i, line) in input.lines().enumerate() {
        match validator.validate_line(line) {
            Ok(Some(tick)) => println!("{}", tick.to_json_line()),
            Ok(None) => {}
            Err(e) => eprintln!(
                "{{\"line\":{},\"error\":\"{}\"}}",
                i + 1,
                escape(&e.to_string())
            ),
        }
    }
    eprintln!(
        "{{\"accepted\":{},\"rejected\":{}}}",
        validator.accepted(),
        validator.rejected()
    );
    if validator.rejected() > 0 {
        exit(2);
    }
}

fn cmd_check(args: &[String]) {
    let path = positional_arg(args);
    let input = read_input(path.as_ref());
    let mut validator = Validator::new();
    let mut per_symbol: BTreeMap<String, u64> = BTreeMap::new();
    let mut errors: Vec<String> = Vec::new();
    let mut first_seq: Option<u64> = None;
    let mut last_seq: Option<u64> = None;
    let mut first_ts: Option<u64> = None;
    let mut last_ts: Option<u64> = None;

    for (i, line) in input.lines().enumerate() {
        match validator.validate_line(line) {
            Ok(Some(tick)) => {
                if first_seq.is_none() {
                    first_seq = Some(tick.seq);
                    first_ts = Some(tick.ts);
                }
                last_seq = Some(tick.seq);
                last_ts = Some(tick.ts);
                *per_symbol.entry(tick.symbol.clone()).or_insert(0) += 1;
            }
            Ok(None) => {}
            Err(e) => {
                if errors.len() < 20 {
                    errors.push(format!(
                        "{{\"line\":{},\"error\":\"{}\"}}",
                        i + 1,
                        escape(&e.to_string())
                    ));
                }
            }
        }
    }

    let symbols_json: Vec<String> = per_symbol
        .iter()
        .map(|(s, n)| format!("\"{}\":{}", escape(s), n))
        .collect();
    println!(
        "{{\"accepted\":{},\"rejected\":{},\"symbols\":{{{}}},\"first_seq\":{},\"last_seq\":{},\"first_ts\":{},\"last_ts\":{},\"errors\":[{}]}}",
        validator.accepted(),
        validator.rejected(),
        symbols_json.join(","),
        first_seq.map(|v| v.to_string()).unwrap_or_else(|| "null".into()),
        last_seq.map(|v| v.to_string()).unwrap_or_else(|| "null".into()),
        first_ts.map(|v| v.to_string()).unwrap_or_else(|| "null".into()),
        last_ts.map(|v| v.to_string()).unwrap_or_else(|| "null".into()),
        errors.join(",")
    );
    if validator.rejected() > 0 {
        exit(2);
    }
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.is_empty() {
        usage();
    }
    match args[0].as_str() {
        "generate" => cmd_generate(&args[1..]),
        "validate" => cmd_validate(&args[1..]),
        "check" => cmd_check(&args[1..]),
        _ => usage(),
    }
}
