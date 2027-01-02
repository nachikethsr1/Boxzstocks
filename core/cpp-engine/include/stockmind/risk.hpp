#pragma once

// Pre-trade risk manager. Enforces the global envelope independently of the
// active strategy mode:
//   * session max-loss halt (drawdown from initial cash stops new buys)
//   * maximum concurrent positions
//   * maximum position value as a fraction of equity (order capped there)
//   * per-symbol trade caps and cooldowns (from the mode config)
// Every rejection carries a machine-readable reason for the audit/state output.

#include <cstdint>
#include <map>
#include <string>

#include "stockmind/portfolio.hpp"
#include "stockmind/types.hpp"

namespace stockmind {

enum class RiskDecision { Approved, Rejected };

struct RiskResult {
    RiskDecision decision = RiskDecision::Rejected;
    std::string reason;
    double approvedQuantity = 0.0;  // may be capped below the requested quantity

    bool approved() const { return decision == RiskDecision::Approved; }
};

class RiskManager {
public:
    RiskManager(GlobalConfig global, ModeConfig mode)
        : global_(global), mode_(mode) {}

    // Called every tick (before strategy evaluation) so the max-loss halt
    // state is always current. Returns true while halted.
    bool update(double equity);

    bool halted() const { return halted_; }
    const std::string& haltReason() const { return haltReason_; }
    double sessionLossFraction(double equity) const;

    // Validate (and possibly cap) a buy. `lastPrices` used for equity/limits.
    RiskResult checkBuy(const std::string& symbol, double requestedQty, double refPrice,
                        double equity, const Portfolio& portfolio, std::uint64_t symbolTick);

    // Validate a sell. Sells that only reduce exposure are always allowed
    // (even while halted) subject to cooldown/cap bookkeeping.
    RiskResult checkSell(const std::string& symbol, double requestedQty,
                         std::uint64_t symbolTick);

    // Record an executed trade for cooldown/cap accounting.
    void recordTrade(const std::string& symbol, std::uint64_t symbolTick);

    std::int64_t tradesForSymbol(const std::string& symbol) const;

    const GlobalConfig& global() const { return global_; }
    const ModeConfig& mode() const { return mode_; }

private:
    GlobalConfig global_;
    ModeConfig mode_;
    bool halted_ = false;
    std::string haltReason_;
    std::map<std::string, std::uint64_t> lastTradeTick_;
    std::map<std::string, std::int64_t> tradeCounts_;
};

}  // namespace stockmind
