#include "stockmind/execution.hpp"

namespace stockmind {

FillEstimate ExecutionSimulator::estimate(Side side, const Tick& tick, double qty) const {
    FillEstimate fill;
    const double slip = config_.slippageBps * 1e-4;
    // Buys cross to the ask and slip up; sells cross to the bid and slip down.
    fill.price = (side == Side::Buy) ? tick.ask * (1.0 + slip) : tick.bid * (1.0 - slip);
    fill.notional = qty * fill.price;
    fill.fee = feeFor(fill.notional);
    return fill;
}

FillEstimate ExecutionSimulator::estimateBuy(const Tick& tick, double qty) const {
    return estimate(Side::Buy, tick, qty);
}

FillEstimate ExecutionSimulator::estimateSell(const Tick& tick, double qty) const {
    return estimate(Side::Sell, tick, qty);
}

}  // namespace stockmind
