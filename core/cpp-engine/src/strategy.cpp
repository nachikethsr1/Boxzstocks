#include "stockmind/strategy.hpp"

#include <algorithm>
#include <cmath>

namespace stockmind {
namespace {

double clamp01(double v) { return std::max(-1.0, std::min(1.0, v)); }

}  // namespace

double Strategy::closedWinRate() const {
    if (closedOutcomes_.empty()) return 0.0;
    std::size_t wins = 0;
    for (double pnl : closedOutcomes_) {
        if (pnl > 0.0) ++wins;
    }
    return static_cast<double>(wins) / static_cast<double>(closedOutcomes_.size());
}

void Strategy::recomputeAdaptation() {
    if (!mode_.primeAdaptationEnabled || closedOutcomes_.size() < 5) {
        adaptationFactor_ = 1.0;
        return;
    }
    // winRate 0 -> 0.5 (much more cautious), 0.5 -> 1.0, 1 -> 1.5 (bounded).
    adaptationFactor_ = std::max(0.5, std::min(1.5, 0.5 + closedWinRate()));
}

void Strategy::onTradeClosed(double realizedPnl) {
    closedOutcomes_.push_back(realizedPnl);
    if (closedOutcomes_.size() > 50) closedOutcomes_.pop_front();
    recomputeAdaptation();
}

double Strategy::effectiveMinStrength() const {
    if (!mode_.primeAdaptationEnabled) return mode_.minSignalStrength;
    const double scaled = mode_.minSignalStrength / adaptationFactor_;
    return std::max(0.05, std::min(1.0, scaled));
}

double Strategy::effectiveTargetFraction() const {
    double target = mode_.targetPositionFraction;
    if (mode_.primeAdaptationEnabled) target *= adaptationFactor_;
    return std::max(0.0, std::min(1.0, target));
}

StrategyDecision Strategy::evaluate(const IndicatorSet& ind, bool currentlyLong,
                                    const std::optional<Prediction>& prediction) const {
    StrategyDecision d;
    d.effectiveMinStrength = effectiveMinStrength();

    if (!ind.ready()) {
        d.reason = "warming up indicators";
        return d;
    }

    const double last = ind.last();
    // Trend: fast/slow SMA separation, squashed to [-1, 1].
    const double trendRel = last > 0.0 ? (ind.smaFast() - ind.smaSlow()) / last : 0.0;
    const double trendScore = std::tanh(trendRel * 250.0);
    // Momentum over the momentum window.
    const double momentumScore = clamp01(ind.momentum() * 30.0);
    // RSI: oversold biases long (mean reversion), overbought biases short.
    const double rsiComponent = clamp01((50.0 - ind.rsi14()) / 25.0);
    // High realized volatility dampens conviction rather than inventing edge.
    const double volAdj = std::exp(-ind.realizedVolatility() * 100.0);

    const double technical = clamp01(0.5 * trendScore + 0.3 * momentumScore + 0.2 * rsiComponent) * volAdj;
    d.technicalScore = technical;

    // Prediction contribution (only when it passes the mode's quality gates).
    double predictionScore = 0.0;
    bool predictionUsable = false;
    bool predictionRejected = false;
    if (prediction.has_value()) {
        d.confidenceGate = prediction->confidence;
        const bool confidentEnough = prediction->confidence >= mode_.minPredictionConfidence;
        const bool certainEnough = prediction->uncertainty <= mode_.maxUncertainty;
        if (confidentEnough && certainEnough && !prediction->expectedReturns.empty()) {
            predictionUsable = true;
            const double confidenceWeight = std::max(0.0, (prediction->confidence - 0.5) * 2.0);
            predictionScore = clamp01(prediction->expectedReturns.front() * 400.0) * confidenceWeight;
        } else {
            predictionRejected = true;
        }
    }
    d.predictionScore = predictionScore;

    const double combined = predictionUsable ? (0.6 * technical + 0.4 * predictionScore) : technical;
    d.score = combined;
    const double threshold = d.effectiveMinStrength;

    // Exit rule: a clearly negative combined score closes a long.
    if (currentlyLong && combined <= -threshold * 0.5) {
        d.action = SignalAction::Sell;
        d.reason = "exit signal (score below -threshold/2)";
        return d;
    }
    if (combined < threshold) {
        d.action = SignalAction::Hold;
        d.reason = predictionRejected ? "below threshold; prediction gated out"
                                      : "below signal threshold";
        return d;
    }

    // BUY candidate: apply mode confirmation rules.
    const bool trendAgrees = trendScore > 0.05;
    const bool momentumAgrees = momentumScore > 0.0;
    const bool rsiNotExtreme = ind.rsi14() < 80.0;
    const bool volumeOk = ind.volumeRatio() >= 0.8;
    int confirmations = (trendAgrees ? 1 : 0) + (momentumAgrees ? 1 : 0) +
                        (rsiNotExtreme ? 1 : 0) + (volumeOk ? 1 : 0);
    if (predictionUsable && predictionScore > 0.0) ++confirmations;

    // Mean-reversion exception: deeply oversold + allowed by mode.
    const bool meanReversionOverride =
        mode_.allowMeanReversionTrades && ind.rsi14() <= 30.0 && combined > threshold * 1.2;

    if (mode_.requireTrendAgreement && !trendAgrees && !meanReversionOverride) {
        d.action = SignalAction::Hold;
        d.reason = "trend agreement required by mode";
        return d;
    }
    // HIGH considers opportunities with a single confirmation; LOW demands
    // at least three. Derived from the mode's strength gate so the shipped
    // configs produce the documented behaviour without hardcoding mode names.
    const int requiredConfirmations = (threshold >= 0.60) ? 3 : (threshold >= 0.45 ? 2 : 1);
    if (confirmations < requiredConfirmations && !meanReversionOverride) {
        d.action = SignalAction::Hold;
        d.reason = "insufficient confirmations (" + std::to_string(confirmations) + ")";
        return d;
    }
    if (prediction.has_value() && prediction->regime == "HIGH_VOLATILITY" &&
        combined < threshold * 1.25 && !meanReversionOverride) {
        d.action = SignalAction::Hold;
        d.reason = "HIGH_VOLATILITY regime demands stronger score";
        return d;
    }

    d.action = SignalAction::Buy;
    d.reason = "buy signal: score " + std::to_string(combined);
    return d;
}

}  // namespace stockmind
