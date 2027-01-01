#pragma once

// Simulated execution: fills cross the quoted spread (buys pay the ask,
// sells receive the bid), plus configurable slippage (bps) and fees
// (bps + flat). A fill never assumes a price better than the quote —
// this is one of the places the simulation refuses to invent edge.

#include "stockmind/types.hpp"

namespace stockmind {

struct FillEstimate {
    double price = 0.0;    // effective fill price per share
    double fee = 0.0;      // total fee for the order
    double notional = 0.0; // qty * price (excluding fee)
};

class ExecutionSimulator {
public:
    explicit ExecutionSimulator(GlobalConfig config) : config_(config) {}

    FillEstimate estimateBuy(const Tick& tick, double qty) const;
    FillEstimate estimateSell(const Tick& tick, double qty) const;

    double feeFor(double notional) const {
        return notional * config_.feeBps * 1e-4 + config_.flatFee;
    }

private:
    FillEstimate estimate(Side side, const Tick& tick, double qty) const;
    GlobalConfig config_;
};

}  // namespace stockmind
