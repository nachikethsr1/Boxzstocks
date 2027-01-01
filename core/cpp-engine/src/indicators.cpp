#include "stockmind/indicators.hpp"

#include <algorithm>
#include <cmath>

namespace stockmind {

double IndicatorSet::smaOf(const std::deque<double>& xs, int window) {
    if (xs.empty()) return 0.0;
    const std::size_t n = std::min<std::size_t>(xs.size(), static_cast<std::size_t>(window));
    double sum = 0.0;
    for (std::size_t i = xs.size() - n; i < xs.size(); ++i) sum += xs[i];
    return sum / static_cast<double>(n);
}

void IndicatorSet::recomputeVolatility() {
    const std::size_t n = std::min<std::size_t>(logReturns_.size(),
                                                static_cast<std::size_t>(kVolWindow));
    if (n < 2) {
        vol_ = 0.0;
        return;
    }
    double mean = 0.0;
    for (std::size_t i = logReturns_.size() - n; i < logReturns_.size(); ++i) {
        mean += logReturns_[i];
    }
    mean /= static_cast<double>(n);
    double var = 0.0;
    for (std::size_t i = logReturns_.size() - n; i < logReturns_.size(); ++i) {
        double d = logReturns_[i] - mean;
        var += d * d;
    }
    vol_ = std::sqrt(var / static_cast<double>(n - 1));
}

void IndicatorSet::updateRsi(double change) {
    const double gain = change > 0.0 ? change : 0.0;
    const double loss = change < 0.0 ? -change : 0.0;
    if (!rsiSeeded_) {
        seedGain_ += gain;
        seedLoss_ += loss;
        ++seedCount_;
        if (seedCount_ >= kRsiPeriod) {
            avgGain_ = seedGain_ / kRsiPeriod;
            avgLoss_ = seedLoss_ / kRsiPeriod;
            rsiSeeded_ = true;
        } else {
            return;
        }
    } else {
        avgGain_ = (avgGain_ * (kRsiPeriod - 1) + gain) / kRsiPeriod;
        avgLoss_ = (avgLoss_ * (kRsiPeriod - 1) + loss) / kRsiPeriod;
    }
    if (avgLoss_ == 0.0) {
        rsi_ = avgGain_ > 0.0 ? 100.0 : 50.0;
    } else {
        rsi_ = 100.0 - 100.0 / (1.0 + avgGain_ / avgLoss_);
    }
}

void IndicatorSet::update(const Tick& tick) {
    ++ticks_;
    bid_ = tick.bid;
    ask_ = tick.ask;
    last_ = tick.last;
    lastVolume_ = tick.volume;
    if (ticks_ == 1) sessionOpen_ = tick.mid();

    closes_.push_back(tick.last);
    if (closes_.size() > kMaxHistory) closes_.pop_front();
    volumes_.push_back(tick.volume);
    if (volumes_.size() > kMaxHistory) volumes_.pop_front();

    if (prevClose_ > 0.0 && tick.last > 0.0) {
        const double change = tick.last - prevClose_;
        logReturns_.push_back(std::log(tick.last / prevClose_));
        if (logReturns_.size() > 256) logReturns_.pop_front();
        updateRsi(change);
    }
    prevClose_ = tick.last;

    if (ticks_ == 1) {
        emaFast_ = tick.last;
        emaSlow_ = tick.last;
    } else {
        const double alphaFast = 2.0 / (12.0 + 1.0);
        const double alphaSlow = 2.0 / (26.0 + 1.0);
        emaFast_ = tick.last * alphaFast + emaFast_ * (1.0 - alphaFast);
        emaSlow_ = tick.last * alphaSlow + emaSlow_ * (1.0 - alphaSlow);
    }
    recomputeVolatility();
}

double IndicatorSet::momentum() const {
    if (closes_.size() <= static_cast<std::size_t>(kMomentumWindow)) return 0.0;
    const double past = closes_[closes_.size() - 1 - static_cast<std::size_t>(kMomentumWindow)];
    if (past <= 0.0 || last_ <= 0.0) return 0.0;
    return std::log(last_ / past);
}

double IndicatorSet::volumeRatio() const {
    if (volumes_.empty()) return 0.0;
    const std::size_t n = std::min<std::size_t>(volumes_.size(),
                                                static_cast<std::size_t>(kVolumeWindow));
    double sum = 0.0;
    for (std::size_t i = volumes_.size() - n; i < volumes_.size(); ++i) sum += volumes_[i];
    const double avg = sum / static_cast<double>(n);
    return avg > 0.0 ? lastVolume_ / avg : 0.0;
}

}  // namespace stockmind
