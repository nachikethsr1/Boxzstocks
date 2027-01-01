#!/usr/bin/env bash
# Build/test every component that has a toolchain available on this machine.
# Missing toolchains are reported loudly, never silently skipped as "passed".
set -u
cd "$(dirname "$0")/.."
failures=0

step() { echo; echo "=== $* ==="; }

step "C++ engine (make test + bench)"
if command -v g++ >/dev/null; then
  make -C core/cpp-engine test || failures=$((failures+1))
  make -C core/cpp-engine bench || failures=$((failures+1))
else
  echo "SKIP: g++ not found"; failures=$((failures+1))
fi

step "Rust infrastructure (cargo test)"
if command -v cargo >/dev/null; then
  cargo test --manifest-path core/rust-infrastructure/Cargo.toml || failures=$((failures+1))
else
  echo "SKIP: cargo not found (install Rust via https://rustup.rs; CI always runs this)"
fi

step "Python intelligence (unittest)"
if python3 -c "import torch" 2>/dev/null; then
  python3 -m unittest discover -s intelligence/tests -t . || failures=$((failures+1))
else
  echo "SKIP: torch not installed (pip install -r intelligence/requirements.txt)"
fi

step "Dashboard (npm ci + build)"
if command -v npm >/dev/null; then
  (cd apps/dashboard && npm ci --no-audit --no-fund && npm run build) || failures=$((failures+1))
else
  echo "SKIP: npm not found"
fi

echo
if [ "$failures" -gt 0 ]; then
  echo "build_all: $failures step(s) FAILED"
  exit 1
fi
echo "build_all: all executed steps passed"
