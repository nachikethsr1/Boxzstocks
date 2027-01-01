#pragma once

// Streaming technical indicators over the tick `last` series of one symbol.
// Ring buffers bound memory; updates are O(1) amortized except the small
// fixed windows (SMA 30 / RSI Wilder smoothing / vol 50) which stay cheap
// and allocation-free after warm-up.

#include <cstdint>
#include <deque>
#include <string>

#include "stockmind/types.hpp"

namespace stockmind {

class IndicatorSet {
public:
    static constexpr std::size_t kMaxHistory = 1024;
    static constexpr int kFastWindow = 10;
    static constexpr int kSlowWindow = 30;
    static constexpr int kRsiPeriod = 14;
    static constexpr int kVolWindow = 50;
    static constexpr int kMomentumWindow = 20;
    static constexpr int kVolumeWindow = 30;

    explicit IndicatorSet(std::string symbol) : symbol_(std::move(symbol)) {}

    void update(const Tick& tick);

    const std::string& symbol() const { return symbol_; }
    std::uint64_t ticks() const { return ticks_; }
    double last() const { return last_; }
    double bid() const { return bid_; }
    double ask() const { return ask_; }
    double lastVolume() const { return lastVolume_; }
    // Session open reference = first observed mid.
    double sessionOpen() const { return sessionOpen_; }
    double changePct() const {
        return sessionOpen_ > 0.0 ? (last_ / sessionOpen_ - 1.0) * 100.0 : 0.0;
    }

    bool ready() const { return ticks_ >= static_cast<std::uint64_t>(kSlowWindow); }

    double smaFast() const { return smaOf(closes_, kFastWindow); }
    double smaSlow() const { return smaOf(closes_, kSlowWindow); }
    double emaFast() const { return emaFast_; }
    double emaSlow() const { return emaSlow_; }
    // Wilder RSI in [0,100]; 50 when undefined (too few samples / flat).
    double rsi14() const { return rsi_; }
    // Per-tick stddev of log-returns over the vol window.
    double realizedVolatility() const { return vol_; }
    // (last / close_kMomentumWindowAgo - 1) log-return.
    double momentum() const;
    // Last volume relative to trailing average volume.
    double volumeRatio() const;

private:
    static double smaOf(const std::deque<double>& xs, int window);
    void recomputeVolatility();
    void updateRsi(double change);

    std::string symbol_;
    std::uint64_t ticks_ = 0;
    double last_ = 0.0;
    double bid_ = 0.0;
    double ask_ = 0.0;
    double lastVolume_ = 0.0;
    double sessionOpen_ = 0.0;
    double prevClose_ = 0.0;

    std::deque<double> closes_;
    std::deque<double> logReturns_;
    std::deque<double> volumes_;

    double emaFast_ = 0.0;
    double emaSlow_ = 0.0;
    double rsi_ = 50.0;
    double avgGain_ = 0.0;
    double avgLoss_ = 0.0;
    double seedGain_ = 0.0;
    double seedLoss_ = 0.0;
    int seedCount_ = 0;
    bool rsiSeeded_ = false;
    double vol_ = 0.0;
};

}  // namespace stockmind
