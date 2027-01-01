#include "stockmind/risk.hpp"

#include <algorithm>

namespace stockmind {
namespace {

RiskResult rejected(const std::string& reason) {
    RiskResult r;
    r.decision = RiskDecision::Rejected;
    r.reason = reason;
    return r;
}

RiskResult approved(double qty, const std::string& note = "") {
    RiskResult r;
    r.decision = RiskDecision::Approved;
    r.approvedQuantity = qty;
    r.reason = note;
    return r;
}

}  // namespace

double RiskManager::sessionLossFraction(double equity) const {
    if (global_.initialCash <= 0.0) return 0.0;
    const double loss = (global_.initialCash - equity) / global_.initialCash;
    return loss > 0.0 ? loss : 0.0;
}

bool RiskManager::update(double equity) {
    const double lossFraction = sessionLossFraction(equity);
    if (!halted_ && lossFraction >= global_.sessionMaxLossFraction) {
        halted_ = true;
        haltReason_ = "session max-loss limit reached (" +
                      std::to_string(lossFraction * 100.0) + "% >= " +
                      std::to_string(global_.sessionMaxLossFraction * 100.0) + "%)";
    }
    return halted_;
}

std::int64_t RiskManager::tradesForSymbol(const std::string& symbol) const {
    auto it = tradeCounts_.find(symbol);
    return it == tradeCounts_.end() ? 0 : it->second;
}

RiskResult RiskManager::checkBuy(const std::string& symbol, double requestedQty,
                                 double refPrice, double equity,
                                 const Portfolio& portfolio, std::uint64_t symbolTick) {
    if (halted_) return rejected("halted: " + haltReason_);
    if (requestedQty <= 0.0 || refPrice <= 0.0) return rejected("non-positive order");
    if (tradesForSymbol(symbol) >= mode_.maxTradesPerSymbol) {
        return rejected("per-symbol trade cap reached for " + symbol);
    }
    auto last = lastTradeTick_.find(symbol);
    if (last != lastTradeTick_.end() &&
        symbolTick < last->second + static_cast<std::uint64_t>(mode_.tradeCooldownTicks)) {
        return rejected("cooldown active for " + symbol);
    }
    if (!portfolio.hasPosition(symbol) &&
        static_cast<std::int64_t>(portfolio.openPositionCount()) >= global_.maxPositions) {
        return rejected("maximum concurrent positions reached");
    }
    if (portfolio.cash() <= 0.0) return rejected("insufficient virtual cash");

    // Cap the order to the global per-position value fraction.
    const double currentValue = portfolio.quantity(symbol) * refPrice;
    const double maxValue = equity * global_.maxPositionValueFraction;
    const double remaining = maxValue - currentValue;
    if (remaining <= 0.0) return rejected("position value limit reached for " + symbol);
    double qty = std::min(requestedQty, remaining / refPrice);
    if (qty * refPrice < global_.minTradeValue) return rejected("below minimum trade value");
    return approved(qty, qty < requestedQty ? "capped by position value limit" : "");
}

RiskResult RiskManager::checkSell(const std::string& symbol, double requestedQty,
                                  std::uint64_t symbolTick) {
    if (requestedQty <= 0.0) return rejected("non-positive order");
    if (tradesForSymbol(symbol) >= mode_.maxTradesPerSymbol) {
        return rejected("per-symbol trade cap reached for " + symbol);
    }
    // Risk-reducing sells bypass cooldown (especially while halted), but the
    // per-symbol cap above still applies as an absolute bound.
    (void)symbolTick;
    return approved(requestedQty);
}

void RiskManager::recordTrade(const std::string& symbol, std::uint64_t symbolTick) {
    lastTradeTick_[symbol] = symbolTick;
    tradeCounts_[symbol] += 1;
}

}  // namespace stockmind
