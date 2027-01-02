#include "stockmind/inference.hpp"

#include <cmath>

namespace stockmind {
namespace {

double numOr(const JsonValue& j, const char* key, double fallback) {
    const JsonValue* v = j.find(key);
    return v != nullptr ? v->asNumber().value_or(fallback) : fallback;
}

std::string strOr(const JsonValue& j, const char* key, const std::string& fallback) {
    const JsonValue* v = j.find(key);
    return v != nullptr ? v->asString().value_or(fallback) : fallback;
}

std::vector<double> numArrayOr(const JsonValue& j, const char* key) {
    std::vector<double> out;
    const JsonValue* v = j.find(key);
    if (v != nullptr && v->isArray()) {
        for (const auto& item : v->array) {
            if (auto n = item.asNumber()) out.push_back(*n);
        }
    }
    return out;
}

double clampUnit(double v) {
    if (!std::isfinite(v)) return 0.0;
    return v < 0.0 ? 0.0 : (v > 1.0 ? 1.0 : v);
}

}  // namespace

std::optional<JsonPredictionProvider> JsonPredictionProvider::fromJsonText(
    const std::string& text, std::string* error) {
    JsonParseError parseError;
    auto parsed = parseJson(text, &parseError);
    if (!parsed.has_value()) {
        if (error) *error = "prediction bundle parse error: " + parseError.message;
        return std::nullopt;
    }
    const JsonValue& root = *parsed;
    if (!root.isObject()) {
        if (error) *error = "prediction bundle must be a JSON object";
        return std::nullopt;
    }
    JsonPredictionProvider provider;
    if (const JsonValue* model = root.find("model")) {
        provider.modelName_ = strOr(*model, "name", "unknown");
        if (const JsonValue* params = model->find("parameters")) {
            provider.modelParameters_ = params->asInt().value_or(0);
        }
    }
    const JsonValue* list = root.find("predictions");
    if (list == nullptr || !list->isArray()) {
        if (error) *error = "prediction bundle missing 'predictions' array";
        return std::nullopt;
    }
    for (const JsonValue& item : list->array) {
        Prediction p;
        p.symbol = strOr(item, "symbol", "");
        if (p.symbol.empty()) continue;
        p.expectedReturns = numArrayOr(item, "expected_returns");
        p.volatility = std::max(0.0, numOr(item, "volatility", 0.0));
        p.regime = strOr(item, "regime", "");
        p.regimeProbabilities = numArrayOr(item, "regime_probabilities");
        p.signal = strOr(item, "signal", "HOLD");
        p.signalProbabilities = numArrayOr(item, "signal_probabilities");
        p.confidence = clampUnit(numOr(item, "confidence", 0.0));
        p.uncertainty = clampUnit(numOr(item, "uncertainty", 1.0));
        if (const JsonValue* horizons = item.find("horizons_ticks")) {
            if (horizons->isArray()) {
                for (const auto& h : horizons->array) {
                    if (auto n = h.asInt()) p.horizonsTicks.push_back(*n);
                }
            }
        }
        provider.indexBySymbol_[p.symbol] = provider.predictions_.size();
        provider.predictions_.push_back(std::move(p));
    }
    return provider;
}

std::optional<Prediction> JsonPredictionProvider::predictionFor(const std::string& symbol) const {
    auto it = indexBySymbol_.find(symbol);
    if (it == indexBySymbol_.end()) return std::nullopt;
    return predictions_[it->second];
}

}  // namespace stockmind
