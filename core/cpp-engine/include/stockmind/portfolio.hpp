#pragma once

// Virtual wallet and long-only portfolio accounting: cash, positions with
// fee-inclusive average cost, realized/unrealized P&L. Short selling is not
// modeled — quantities can never go negative (a deliberate safety property).

#include <cstdint>
#include <map>
#include <optional>
#include <string>

#include "stockmind/types.hpp"

namespace stockmind {

class Portfolio {
public:
    explicit Portfolio(double initialCash) : cash_(initialCash), initialCash_(initialCash) {}

    double cash() const { return cash_; }
    double initialCash() const { return initialCash_; }
    double realizedPnl() const { return realizedPnl_; }
    double totalFeesPaid() const { return totalFees_; }
    const std::map<std::string, Position>& positions() const { return positions_; }

    std::optional<Position> position(const std::string& symbol) const {
        auto it = positions_.find(symbol);
        if (it == positions_.end()) return std::nullopt;
        return it->second;
    }

    double quantity(const std::string& symbol) const {
        auto it = positions_.find(symbol);
        return it == positions_.end() ? 0.0 : it->second.quantity;
    }

    bool hasPosition(const std::string& symbol) const { return quantity(symbol) > 0.0; }
    std::size_t openPositionCount() const { return positions_.size(); }

    // Market value using the supplied last prices (falls back to avg cost).
    double positionsValue(const std::map<std::string, double>& lastPrices) const;
    double equity(const std::map<std::string, double>& lastPrices) const {
        return cash_ + positionsValue(lastPrices);
    }
    double unrealizedPnl(const std::map<std::string, double>& lastPrices) const;

    // Apply a filled buy: debits cash + fee, updates average cost.
    // Caller (execution/risk) must have validated affordability and limits.
    void applyBuy(const std::string& symbol, double qty, double fillPrice, double fee);

    // Apply a filled sell: credits cash - fee, realizes P&L. Returns the
    // realized P&L of this closing (partial) sale.
    double applySell(const std::string& symbol, double qty, double fillPrice, double fee);

private:
    double cash_;
    double initialCash_;
    double realizedPnl_ = 0.0;
    double totalFees_ = 0.0;
    std::map<std::string, Position> positions_;  // only qty > 0 entries
};

}  // namespace stockmind
