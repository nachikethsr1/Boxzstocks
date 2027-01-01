#include "stockmind/portfolio.hpp"

#include <algorithm>
#include <cmath>

namespace stockmind {

double Portfolio::positionsValue(const std::map<std::string, double>& lastPrices) const {
    double total = 0.0;
    for (const auto& [symbol, pos] : positions_) {
        auto it = lastPrices.find(symbol);
        const double px = it != lastPrices.end() ? it->second : pos.avgCost;
        total += pos.quantity * px;
    }
    return total;
}

double Portfolio::unrealizedPnl(const std::map<std::string, double>& lastPrices) const {
    double total = 0.0;
    for (const auto& [symbol, pos] : positions_) {
        auto it = lastPrices.find(symbol);
        const double px = it != lastPrices.end() ? it->second : pos.avgCost;
        total += pos.quantity * (px - pos.avgCost);
    }
    return total;
}

void Portfolio::applyBuy(const std::string& symbol, double qty, double fillPrice, double fee) {
    if (qty <= 0.0) return;
    cash_ -= qty * fillPrice + fee;
    totalFees_ += fee;
    auto it = positions_.find(symbol);
    if (it == positions_.end()) {
        positions_[symbol] = Position{symbol, qty, fillPrice + fee / qty};
    } else {
        const double newQty = it->second.quantity + qty;
        // Fee-inclusive average cost keeps realized P&L honest.
        it->second.avgCost =
            (it->second.avgCost * it->second.quantity + fillPrice * qty + fee) / newQty;
        it->second.quantity = newQty;
    }
}

double Portfolio::applySell(const std::string& symbol, double qty, double fillPrice, double fee) {
    auto it = positions_.find(symbol);
    if (it == positions_.end() || qty <= 0.0) return 0.0;
    const double sellQty = std::min(qty, it->second.quantity);
    const double proceeds = sellQty * fillPrice - fee;
    const double realized = proceeds - sellQty * it->second.avgCost;
    cash_ += proceeds;
    totalFees_ += fee;
    realizedPnl_ += realized;
    it->second.quantity -= sellQty;
    if (it->second.quantity <= 1e-12) {
        positions_.erase(it);
    }
    return realized;
}

}  // namespace stockmind
