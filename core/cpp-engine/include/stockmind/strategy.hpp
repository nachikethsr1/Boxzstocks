#pragma once

// Strategy layer: turns per-symbol indicator state (+ optional model
// prediction) into a trade decision under the active mode config.
//
// Modes (configs/modes/*.json):
//   LOW      strong confirmation, trend agreement required, small targets
//   BALANCED moderate gates, trend/volume/volatility considered
//   HIGH     weak gates, evaluates more opportunities (global risk still binds)
//   PRIME    technicals + prediction + volatility + regime; bounded
//            adaptation of thresholds/sizes from rolling simulated outcomes,
//            clamped so it can never loosen global risk limits
//
// The strategy only ever proposes orders; RiskManager still has final say.

#include <deque>
#include <optional>

#include "stockmind/indicators.hpp"
#include "stockmind/types.hpp"

namespace stockmind {

struct StrategyDecision {
    SignalAction action = SignalAction::Hold;
    double score = 0.0;              // combined score in [-1, 1]
    double technicalScore = 0.0;
    double predictionScore = 0.0;    // 0 when no prediction available
    double effectiveMinStrength = 0.0;
    double confidenceGate = 0.0;
    std::string reason;
};

class Strategy {
public:
    explicit Strategy(ModeConfig mode) : mode_(mode) {}

    const ModeConfig& mode() const { return mode_; }

    // PRIME adaptation factor in [0.5, 1.5] (1.0 for non-PRIME modes or
    // before enough closed trades exist). >1 = recent simulated performance
    // good (slightly lower gates, slightly larger targets); <1 = poor
    // (higher gates, smaller targets). Always bounded.
    double adaptationFactor() const { return adaptationFactor_; }
    std::size_t closedTradeSamples() const { return closedOutcomes_.size(); }
    double closedWinRate() const;

    // Feed a realized P&L when a position (partly) closes. Drives PRIME
    // adaptation; recorded for all modes for reporting.
    void onTradeClosed(double realizedPnl);

    double effectiveMinStrength() const;
    double effectiveTargetFraction() const;

    StrategyDecision evaluate(const IndicatorSet& indicators,
                              bool currentlyLong,
                              const std::optional<Prediction>& prediction) const;

private:
    void recomputeAdaptation();

    ModeConfig mode_;
    std::deque<double> closedOutcomes_;  // realized P&L per closing sale, capped
    double adaptationFactor_ = 1.0;
};

}  // namespace stockmind
