#pragma once

// Core domain types shared across the C++ engine: Tick v1, mode/global
// configuration, model predictions and simulation records.

#include <cstdint>
#include <optional>
#include <string>
#include <vector>

#include "stockmind/json_min.hpp"

namespace stockmind {

struct Tick {
    std::uint64_t seq = 0;
    std::string symbol;
    std::uint64_t ts = 0;
    double bid = 0.0;
    double ask = 0.0;
    double last = 0.0;
    double volume = 0.0;

    double mid() const { return (bid + ask) * 0.5; }
};

enum class Side { Buy, Sell };

inline const char* sideName(Side s) { return s == Side::Buy ? "BUY" : "SELL"; }

enum class SignalAction { Buy, Sell, Hold };

inline const char* signalName(SignalAction a) {
    switch (a) {
        case SignalAction::Buy: return "BUY";
        case SignalAction::Sell: return "SELL";
        case SignalAction::Hold: return "HOLD";
    }
    return "HOLD";
}

// Per-mode strategy configuration (configs/modes/<mode>.json).
struct ModeConfig {
    std::string mode = "BALANCED";
    std::string description;
    double minSignalStrength = 0.50;       // |combined score| needed to trade
    double minPredictionConfidence = 0.50; // applied when a prediction exists
    double maxUncertainty = 0.75;          // reject predictions noisier than this
    double targetPositionFraction = 0.10;  // of equity, per symbol target
    std::int64_t tradeCooldownTicks = 10;  // per-symbol ticks between trades
    bool requireTrendAgreement = true;
    bool allowMeanReversionTrades = true;
    std::int64_t maxTradesPerSymbol = 60;
    bool primeAdaptationEnabled = false;

    static ModeConfig balancedDefault() { return ModeConfig{}; }
    static std::optional<ModeConfig> fromJson(const JsonValue& j, std::string* error = nullptr);
};

// Global simulation/risk envelope (configs/global.json). Modes may tighten
// but never loosen these bounds; RiskManager enforces them unconditionally.
struct GlobalConfig {
    double initialCash = 100000.0;
    double feeBps = 2.0;
    double flatFee = 0.0;
    double slippageBps = 3.0;
    double maxPositionValueFraction = 0.25;
    std::int64_t maxPositions = 8;
    double sessionMaxLossFraction = 0.10;
    bool allowFractionalShares = true;
    double minTradeValue = 10.0;

    static std::optional<GlobalConfig> fromJson(const JsonValue& j, std::string* error = nullptr);
};

// One symbol's model prediction (predictions bundle v1, produced by Python).
// Estimates under uncertainty — never treated as certain by the engine.
struct Prediction {
    std::string symbol;
    std::vector<double> expectedReturns;     // expected log-return per horizon
    std::vector<std::int64_t> horizonsTicks; // matching horizons
    double volatility = 0.0;
    std::string regime;                      // TRENDING_UP/DOWN, MEAN_REVERTING, HIGH_VOLATILITY
    std::vector<double> regimeProbabilities;
    std::string signal;                      // BUY / SELL / HOLD (model's own head)
    std::vector<double> signalProbabilities;
    double confidence = 0.0;                 // [0,1]
    double uncertainty = 1.0;                // [0,1], higher = less certain
};

struct Position {
    std::string symbol;
    double quantity = 0.0;  // long-only; never negative by construction
    double avgCost = 0.0;   // fee-inclusive average entry price
};

struct Trade {
    std::uint64_t seq = 0;
    std::uint64_t ts = 0;
    std::string symbol;
    Side side = Side::Buy;
    double quantity = 0.0;
    double price = 0.0;          // actual fill price (after spread+slippage)
    double fee = 0.0;
    double notional = 0.0;       // quantity * price
    double realizedPnl = 0.0;    // only meaningful on sells
};

}  // namespace stockmind
