// Micro-benchmark: full engine tick path (indicators -> strategy -> risk ->
// execution -> portfolio) on a deterministic synthetic stream.
// Numbers are printed to stdout; see benchmarks/README.md for recorded runs.

#include <chrono>
#include <cmath>
#include <iostream>
#include <memory>

#include "stockmind/engine.hpp"

using namespace stockmind;

int main(int argc, char** argv) {
    const int tickCount = argc > 1 ? std::atoi(argv[1]) : 1000000;
    const char* symbols[] = {"ACME", "NOVQ", "HELX", "ORBL", "PINE", "ZETA"};

    GlobalConfig global;
    global.initialCash = 1000000.0;
    ModeConfig mode;
    mode.mode = "BALANCED";
    SimulationEngine engine(global, mode, std::make_shared<NullPredictionProvider>());

    // Deterministic LCG-driven random walk (no fixture files needed).
    std::uint64_t state = 0x2545F4914F6CDD1DULL;
    auto nextUniform = [&]() {
        state = state * 6364136223846793005ULL + 1442695040888963407ULL;
        return static_cast<double>((state >> 11) & ((1ULL << 53) - 1)) /
               static_cast<double>(1ULL << 53);
    };
    double prices[6] = {142.5, 38.2, 265.0, 83.7, 57.9, 119.3};

    const auto start = std::chrono::steady_clock::now();
    for (int i = 0; i < tickCount; ++i) {
        const int s = i % 6;
        const double shock = (nextUniform() - 0.5) * 0.004;
        prices[s] *= std::exp(shock);
        Tick tick;
        tick.seq = static_cast<std::uint64_t>(i + 1);
        tick.symbol = symbols[s];
        tick.ts = 1700000000ULL + static_cast<std::uint64_t>(i);
        const double halfSpread = prices[s] * 0.0003;
        tick.bid = prices[s] - halfSpread;
        tick.ask = prices[s] + halfSpread;
        tick.last = prices[s];
        tick.volume = 500.0 + nextUniform() * 4500.0;
        engine.onTick(tick);
    }
    const auto end = std::chrono::steady_clock::now();
    const double seconds = std::chrono::duration<double>(end - start).count();
    const double tps = seconds > 0 ? tickCount / seconds : 0.0;

    std::cout << "ticks=" << tickCount << "\n";
    std::cout << "elapsed_s=" << seconds << "\n";
    std::cout << "ticks_per_second=" << tps << "\n";
    std::cout << "orders_filled=" << engine.stats().ordersFilled << "\n";
    std::cout << "equity=" << engine.equity() << "\n";
    return 0;
}
