#pragma once

// SimulationEngine: the virtual trading environment.
//   ticks -> per-symbol indicators -> strategy decision -> risk check ->
//   simulated execution (spread/fees/slippage) -> portfolio accounting
//
// Long-only, fictional/historical-replay data only. The engine exposes a
// JSON snapshot (state v1) consumed by the dashboard and tests.

#include <cstdint>
#include <map>
#include <memory>
#include <optional>
#include <string>
#include <vector>

#include "stockmind/execution.hpp"
#include "stockmind/indicators.hpp"
#include "stockmind/inference.hpp"
#include "stockmind/json_min.hpp"
#include "stockmind/portfolio.hpp"
#include "stockmind/risk.hpp"
#include "stockmind/strategy.hpp"
#include "stockmind/types.hpp"

namespace stockmind {

struct EngineStats {
    std::uint64_t ticksProcessed = 0;
    std::uint64_t ordersAttempted = 0;
    std::uint64_t ordersFilled = 0;
    std::uint64_t ordersRejected = 0;
    std::uint64_t rejectedByRisk = 0;
    std::uint64_t closedSales = 0;
    double grossProfit = 0.0;  // sum of positive realized P&L on closes
    double grossLoss = 0.0;    // sum of negative realized P&L on closes (<= 0)
};

class SimulationEngine {
public:
    SimulationEngine(GlobalConfig global, ModeConfig mode,
                     std::shared_ptr<const IPredictionProvider> predictions);

    // Process one tick. Returns the trades executed as a result (0..n).
    std::vector<Trade> onTick(const Tick& tick);

    JsonValue snapshot() const;
    const EngineStats& stats() const { return stats_; }
    const Portfolio& portfolio() const { return portfolio_; }
    const RiskManager& risk() const { return risk_; }
    const Strategy& strategy() const { return strategy_; }
    double equity() const;

private:
    struct SymbolState {
        IndicatorSet indicators;
        StrategyDecision lastDecision;
        std::vector<double> closeSeries;  // capped, for dashboard charting
        explicit SymbolState(const std::string& s) : indicators(s) {}
    };

    std::map<std::string, double> lastPrices() const;
    void recordTrade(const Trade& trade);

    GlobalConfig global_;
    ModeConfig mode_;
    std::shared_ptr<const IPredictionProvider> predictions_;
    Portfolio portfolio_;
    RiskManager risk_;
    Strategy strategy_;
    ExecutionSimulator execution_;
    EngineStats stats_;
    std::map<std::string, SymbolState> symbols_;
    std::vector<Trade> trades_;
    std::vector<std::pair<std::string, std::string>> rejections_;  // diagnostics (capped)
};

}  // namespace stockmind
