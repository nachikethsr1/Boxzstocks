#include "stockmind/types.hpp"

namespace stockmind {
namespace {

double numOr(const JsonValue& j, const char* key, double fallback) {
    const JsonValue* v = j.find(key);
    if (v == nullptr) return fallback;
    return v->asNumber().value_or(fallback);
}

bool boolOr(const JsonValue& j, const char* key, bool fallback) {
    const JsonValue* v = j.find(key);
    if (v == nullptr) return fallback;
    return v->asBool().value_or(fallback);
}

std::string strOr(const JsonValue& j, const char* key, const std::string& fallback) {
    const JsonValue* v = j.find(key);
    if (v == nullptr) return fallback;
    return v->asString().value_or(fallback);
}

}  // namespace

std::optional<ModeConfig> ModeConfig::fromJson(const JsonValue& j, std::string* error) {
    if (!j.isObject()) {
        if (error) *error = "mode config must be a JSON object";
        return std::nullopt;
    }
    ModeConfig c;
    c.mode = strOr(j, "mode", c.mode);
    c.description = strOr(j, "description", "");
    c.minSignalStrength = numOr(j, "min_signal_strength", c.minSignalStrength);
    c.minPredictionConfidence = numOr(j, "min_prediction_confidence", c.minPredictionConfidence);
    c.maxUncertainty = numOr(j, "max_uncertainty", c.maxUncertainty);
    c.targetPositionFraction = numOr(j, "target_position_fraction", c.targetPositionFraction);
    c.tradeCooldownTicks = static_cast<std::int64_t>(
        numOr(j, "trade_cooldown_ticks", static_cast<double>(c.tradeCooldownTicks)));
    c.requireTrendAgreement = boolOr(j, "require_trend_agreement", c.requireTrendAgreement);
    c.allowMeanReversionTrades = boolOr(j, "allow_mean_reversion_trades", c.allowMeanReversionTrades);
    c.maxTradesPerSymbol = static_cast<std::int64_t>(
        numOr(j, "max_trades_per_symbol", static_cast<double>(c.maxTradesPerSymbol)));
    c.primeAdaptationEnabled = boolOr(j, "prime_adaptation_enabled", c.primeAdaptationEnabled);
    if (c.minSignalStrength < 0.0 || c.minSignalStrength > 1.0 ||
        c.targetPositionFraction <= 0.0 || c.targetPositionFraction > 1.0) {
        if (error) *error = "mode config values out of range (strength in [0,1], target in (0,1])";
        return std::nullopt;
    }
    return c;
}

std::optional<GlobalConfig> GlobalConfig::fromJson(const JsonValue& j, std::string* error) {
    if (!j.isObject()) {
        if (error) *error = "global config must be a JSON object";
        return std::nullopt;
    }
    GlobalConfig c;
    c.initialCash = numOr(j, "initial_cash", c.initialCash);
    c.feeBps = numOr(j, "fee_bps", c.feeBps);
    c.flatFee = numOr(j, "flat_fee", c.flatFee);
    c.slippageBps = numOr(j, "slippage_bps", c.slippageBps);
    c.maxPositionValueFraction = numOr(j, "max_position_value_fraction", c.maxPositionValueFraction);
    c.maxPositions = static_cast<std::int64_t>(numOr(j, "max_positions", static_cast<double>(c.maxPositions)));
    c.sessionMaxLossFraction = numOr(j, "session_max_loss_fraction", c.sessionMaxLossFraction);
    c.allowFractionalShares = boolOr(j, "allow_fractional_shares", c.allowFractionalShares);
    c.minTradeValue = numOr(j, "min_trade_value", c.minTradeValue);
    if (c.initialCash <= 0.0 || c.sessionMaxLossFraction <= 0.0 ||
        c.sessionMaxLossFraction > 1.0 || c.maxPositionValueFraction <= 0.0 ||
        c.maxPositionValueFraction > 1.0 || c.maxPositions < 1) {
        if (error) *error = "global config values out of range";
        return std::nullopt;
    }
    return c;
}

}  // namespace stockmind
