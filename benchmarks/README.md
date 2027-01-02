# Benchmarks

## C++ engine tick-path throughput

Workload: `core/cpp-engine/benchmarks/bench_main.cpp` — 1,000,000 synthetic
ticks across 6 fictional symbols through the full engine path
(indicators → strategy → risk → execution → portfolio), BALANCED mode, no
model predictions loaded, deterministic LCG price walk. Command:
`make -C core/cpp-engine bench`.

Measured runs in the development sandbox (2-core Intel Xeon @ 2.60 GHz,
g++ 12.2, `-O2`, C++20):

| Run | Ticks | Elapsed | Throughput |
| --- | --- | --- | --- |
| 1 | 1,000,000 | 0.82 s | ~1.22M ticks/s |
| 2 | 1,000,000 | 0.91 s | ~1.09M ticks/s |
| 3 | 1,000,000 | 0.95 s | ~1.05M ticks/s |

Notes (honest caveats):

- The synthetic price walk is a pure random walk: the strategy correctly
  produced **0 fills** in these runs, so the measured path is
  indicator/strategy/risk evaluation without order execution dominating.
  Throughput with frequent fills will be somewhat lower.
- These are sandbox numbers for relative regression tracking, not latency
  guarantees for any deployment. No microsecond/millisecond claims are made
  beyond this table.

## Python inference

- ONNX vs PyTorch parity on the exported graph: max abs diff ~1e-6
  (measured, `export_onnx` reports it).
- Training throughput: the 2-epoch quick run (1,500 bars × 6 symbols,
  ~5.8k train windows, 10.98M-param model, CPU, 2 cores) took several
  minutes. Batch inference latency was not benchmarked in this milestone;
  do not quote numbers that were not measured.

## Reproducing

```bash
make -C core/cpp-engine bench          # optional arg: tick count
python3 -m intelligence.inference.export_onnx --checkpoint <ckpt> --out <onnx>
```
