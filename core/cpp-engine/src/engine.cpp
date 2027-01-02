#include "stockmind/engine.hpp"

#include <algorithm>
#include <cmath>

namespace stockmind {

SimulationEngine::SimulationEngine(GlobalConfig global, ModeConfig mode,
                                   std::shared_ptr<const IPredictionProvider> predictions)
    : global_(global),
      mode_(mode),
      predictions_(predictions ? predictions
                               : std::shared_ptr<const IPredictionProvider>(
                                     new NullPredictionProvider())),
      portfolio_(global.initialCash),
      risk_(global, mode),
      strategy_(mode),
      execution_(global) {}

std::map<std::string, double> SimulationEngine::lastPrices() const {
    std::map<std::string, double> prices;
    for (const auto& [symbol, state] : symbols_) {
        prices[symbol] = state.indicators.last();
    }
    return prices;
}

double SimulationEngine::equity() const {
    return portfolio_.equity(lastPrices());
}

void SimulationEngine::recordTrade(const Trade& trade) {
    trades_.push_back(trade);
    risk_.recordTrade(trade.symbol, symbols_.at(trade.symbol).indicators.ticks());
}

std::vector<Trade> SimulationEngine::onTick(const Tick& tick) {
    std::vector<Trade> executed;
    ++stats_.ticksProcessed;

    auto it = symbols_.find(tick.symbol);
    if (it == symbols_.end()) {
        it = symbols_.emplace(tick.symbol, SymbolState(tick.symbol)).first;
    }
    SymbolState& state = it->second;
    state.indicators.update(tick);
    state.closeSeries.push_back(tick.last);
    if (state.closeSeries.size() > 2000) {
        state.closeSeries.erase(state.closeSeries.begin());
    }

    const double currentEquity = equity();
    risk_.update(currentEquity);

    const bool isLong = portfolio_.hasPosition(tick.symbol);
    const auto prediction = predictions_->predictionFor(tick.symbol);
    StrategyDecision decision = strategy_.evaluate(state.indicators, isLong, prediction);

    // Safety override: while the max-loss halt is active, liquidate longs.
    if (risk_.halted() && isLong) {
        decision.action = SignalAction::Sell;
        decision.reason = "risk liquidation (halt active)";
    }
    state.lastDecision = decision;

    if (decision.action == SignalAction::Buy) {
        ++stats_.ordersAttempted;
        const double targetNotional = currentEquity * strategy_.effectiveTargetFraction();
        double requestedQty = targetNotional / tick.ask - portfolio_.quantity(tick.symbol);
        if (!global_.allowFractionalShares) {
            requestedQty = std::floor(requestedQty);
        }
        const RiskResult riskResult = risk_.checkBuy(
            tick.symbol, requestedQty, tick.ask, currentEquity, portfolio_,
            state.indicators.ticks());
        if (!riskResult.approved()) {
            ++stats_.ordersRejected;
            ++stats_.rejectedByRisk;
            if (rejections_.size() < 100) {
                rejections_.emplace_back(tick.symbol, riskResult.reason);
            }
            return executed;
        }
        double qty = riskResult.approvedQuantity;
        FillEstimate fill = execution_.estimateBuy(tick, qty);
        // Affordability: shrink (fractional) or reject (whole-share) honestly.
        const double cash = portfolio_.cash();
        if (fill.notional + fill.fee > cash) {
            const double denom = fill.price * (1.0 + global_.feeBps * 1e-4);
            double affordable = denom > 0.0 ? (cash - global_.flatFee) / denom : 0.0;
            if (!global_.allowFractionalShares) affordable = std::floor(affordable);
            if (affordable <= 0.0 || affordable * fill.price < global_.minTradeValue) {
                ++stats_.ordersRejected;
                if (rejections_.size() < 100) {
                    rejections_.emplace_back(tick.symbol, "insufficient cash after fees");
                }
                return executed;
            }
            qty = affordable;
            fill = execution_.estimateBuy(tick, qty);
        }
        portfolio_.applyBuy(tick.symbol, qty, fill.price, fill.fee);
        Trade trade;
        trade.seq = tick.seq;
        trade.ts = tick.ts;
        trade.symbol = tick.symbol;
        trade.side = Side::Buy;
        trade.quantity = qty;
        trade.price = fill.price;
        trade.fee = fill.fee;
        trade.notional = fill.notional;
        recordTrade(trade);
        ++stats_.ordersFilled;
        executed.push_back(trade);
    } else if (decision.action == SignalAction::Sell && isLong) {
        ++stats_.ordersAttempted;
        const double qty = portfolio_.quantity(tick.symbol);
        const RiskResult riskResult =
            risk_.checkSell(tick.symbol, qty, state.indicators.ticks());
        if (!riskResult.approved()) {
            ++stats_.ordersRejected;
            ++stats_.rejectedByRisk;
            if (rejections_.size() < 100) {
                rejections_.emplace_back(tick.symbol, riskResult.reason);
            }
            return executed;
        }
        const FillEstimate fill = execution_.estimateSell(tick, qty);
        const double realized =
            portfolio_.applySell(tick.symbol, qty, fill.price, fill.fee);
        strategy_.onTradeClosed(realized);
        ++stats_.closedSales;
        if (realized > 0.0) {
            stats_.grossProfit += realized;
        } else {
            stats_.grossLoss += realized;
        }
        Trade trade;
        trade.seq = tick.seq;
        trade.ts = tick.ts;
        trade.symbol = tick.symbol;
        trade.side = Side::Sell;
        trade.quantity = qty;
        trade.price = fill.price;
        trade.fee = fill.fee;
        trade.notional = fill.notional;
        trade.realizedPnl = realized;
        recordTrade(trade);
        ++stats_.ordersFilled;
        executed.push_back(trade);
    }

    return executed;
}

JsonValue SimulationEngine::snapshot() const {
    const auto prices = lastPrices();
    const double currentEquity = portfolio_.equity(prices);

    JsonValue root = JsonValue::makeObject();
    root.set("schema_version", JsonValue::fromNumber(1));
    root.set("generated_by",
             JsonValue::fromString("stockmind-engine 0.1.0 (fictional simulation)"));
    root.set("mode", JsonValue::fromString(mode_.mode));
    root.set("prediction_provider", JsonValue::fromString(predictions_->providerName()));
    {
        JsonValue modelInfo = JsonValue::makeObject();
        modelInfo.set("name", JsonValue::fromString(predictions_->modelName()));
        modelInfo.set("parameters",
                      JsonValue::fromNumber(static_cast<double>(predictions_->modelParameters())));
        root.set("model", std::move(modelInfo));
    }
    root.set("initial_cash", JsonValue::fromNumber(global_.initialCash));
    root.set("ticks_processed", JsonValue::fromNumber(static_cast<double>(stats_.ticksProcessed)));
    root.set("cash", JsonValue::fromNumber(portfolio_.cash()));
    root.set("equity", JsonValue::fromNumber(currentEquity));
    root.set("realized_pnl", JsonValue::fromNumber(portfolio_.realizedPnl()));
    root.set("unrealized_pnl", JsonValue::fromNumber(portfolio_.unrealizedPnl(prices)));
    root.set("total_fees", JsonValue::fromNumber(portfolio_.totalFeesPaid()));

    JsonValue positions = JsonValue::makeArray();
    for (const auto& [symbol, pos] : portfolio_.positions()) {
        const double px = prices.count(symbol) ? prices.at(symbol) : pos.avgCost;
        JsonValue p = JsonValue::makeObject();
        p.set("symbol", JsonValue::fromString(symbol));
        p.set("quantity", JsonValue::fromNumber(pos.quantity));
        p.set("avg_cost", JsonValue::fromNumber(pos.avgCost));
        p.set("last_price", JsonValue::fromNumber(px));
        p.set("market_value", JsonValue::fromNumber(pos.quantity * px));
        p.set("unrealized_pnl", JsonValue::fromNumber(pos.quantity * (px - pos.avgCost)));
        positions.push(std::move(p));
    }
    root.set("positions", std::move(positions));

    JsonValue trades = JsonValue::makeArray();
    for (const Trade& t : trades_) {
        JsonValue tr = JsonValue::makeObject();
        tr.set("seq", JsonValue::fromNumber(static_cast<double>(t.seq)));
        tr.set("ts", JsonValue::fromNumber(static_cast<double>(t.ts)));
        tr.set("symbol", JsonValue::fromString(t.symbol));
        tr.set("side", JsonValue::fromString(sideName(t.side)));
        tr.set("quantity", JsonValue::fromNumber(t.quantity));
        tr.set("price", JsonValue::fromNumber(t.price));
        tr.set("fee", JsonValue::fromNumber(t.fee));
        tr.set("notional", JsonValue::fromNumber(t.notional));
        tr.set("realized_pnl", JsonValue::fromNumber(t.realizedPnl));
        trades.push(std::move(tr));
    }
    root.set("trades", std::move(trades));

    JsonValue symbols = JsonValue::makeArray();
    JsonValue series = JsonValue::makeObject();
    for (const auto& [symbol, state] : symbols_) {
        const IndicatorSet& ind = state.indicators;
        JsonValue s = JsonValue::makeObject();
        s.set("symbol", JsonValue::fromString(symbol));
        s.set("last", JsonValue::fromNumber(ind.last()));
        s.set("bid", JsonValue::fromNumber(ind.bid()));
        s.set("ask", JsonValue::fromNumber(ind.ask()));
        s.set("change_pct", JsonValue::fromNumber(ind.changePct()));
        s.set("ticks", JsonValue::fromNumber(static_cast<double>(ind.ticks())));
        s.set("sma_fast", JsonValue::fromNumber(ind.smaFast()));
        s.set("sma_slow", JsonValue::fromNumber(ind.smaSlow()));
        s.set("ema_fast", JsonValue::fromNumber(ind.emaFast()));
        s.set("ema_slow", JsonValue::fromNumber(ind.emaSlow()));
        s.set("rsi14", JsonValue::fromNumber(ind.rsi14()));
        s.set("volatility", JsonValue::fromNumber(ind.realizedVolatility()));
        s.set("momentum", JsonValue::fromNumber(ind.momentum()));
        s.set("volume_ratio", JsonValue::fromNumber(ind.volumeRatio()));
        s.set("last_volume", JsonValue::fromNumber(ind.lastVolume()));
        s.set("decision", JsonValue::fromString(signalName(state.lastDecision.action)));
        s.set("decision_reason", JsonValue::fromString(state.lastDecision.reason));
        s.set("score", JsonValue::fromNumber(state.lastDecision.score));
        symbols.push(std::move(s));

        JsonValue closes = JsonValue::makeArray();
        for (double c : state.closeSeries) closes.push(JsonValue::fromNumber(c));
        series.set(symbol, std::move(closes));
    }
    root.set("symbols", std::move(symbols));
    root.set("series", std::move(series));

    JsonValue risk = JsonValue::makeObject();
    risk.set("halted", JsonValue::fromBool(risk_.halted()));
    risk.set("halt_reason", JsonValue::fromString(risk_.haltReason()));
    risk.set("session_loss_fraction",
             JsonValue::fromNumber(risk_.sessionLossFraction(currentEquity)));
    risk.set("session_max_loss_fraction",
             JsonValue::fromNumber(global_.sessionMaxLossFraction));
    risk.set("max_position_value_fraction",
             JsonValue::fromNumber(global_.maxPositionValueFraction));
    risk.set("max_positions", JsonValue::fromNumber(static_cast<double>(global_.maxPositions)));
    risk.set("adaptation_factor", JsonValue::fromNumber(strategy_.adaptationFactor()));
    risk.set("closed_trade_samples",
             JsonValue::fromNumber(static_cast<double>(strategy_.closedTradeSamples())));
    risk.set("closed_win_rate", JsonValue::fromNumber(strategy_.closedWinRate()));
    root.set("risk", std::move(risk));

    JsonValue stats = JsonValue::makeObject();
    stats.set("orders_attempted", JsonValue::fromNumber(static_cast<double>(stats_.ordersAttempted)));
    stats.set("orders_filled", JsonValue::fromNumber(static_cast<double>(stats_.ordersFilled)));
    stats.set("orders_rejected", JsonValue::fromNumber(static_cast<double>(stats_.ordersRejected)));
    stats.set("rejected_by_risk", JsonValue::fromNumber(static_cast<double>(stats_.rejectedByRisk)));
    stats.set("closed_sales", JsonValue::fromNumber(static_cast<double>(stats_.closedSales)));
    stats.set("gross_profit", JsonValue::fromNumber(stats_.grossProfit));
    stats.set("gross_loss", JsonValue::fromNumber(stats_.grossLoss));
    const double profitFactor =
        stats_.grossLoss < 0.0 ? stats_.grossProfit / -stats_.grossLoss : 0.0;
    stats.set("profit_factor", JsonValue::fromNumber(profitFactor));
    root.set("stats", std::move(stats));

    JsonValue predictions = JsonValue::makeArray();
    for (const Prediction& p : predictions_->allPredictions()) {
        JsonValue pj = JsonValue::makeObject();
        pj.set("symbol", JsonValue::fromString(p.symbol));
        JsonValue rets = JsonValue::makeArray();
        for (double r : p.expectedReturns) rets.push(JsonValue::fromNumber(r));
        pj.set("expected_returns", std::move(rets));
        pj.set("volatility", JsonValue::fromNumber(p.volatility));
        pj.set("regime", JsonValue::fromString(p.regime));
        pj.set("signal", JsonValue::fromString(p.signal));
        pj.set("confidence", JsonValue::fromNumber(p.confidence));
        pj.set("uncertainty", JsonValue::fromNumber(p.uncertainty));
        predictions.push(std::move(pj));
    }
    root.set("predictions", std::move(predictions));

    return root;
}

}  // namespace stockmind
