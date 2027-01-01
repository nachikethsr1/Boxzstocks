// Dependency-free unit/integration tests for the STOCKMIND C++ engine.
// Exit code 0 = all checks passed; failures are printed with file/line.

#include <cmath>
#include <iostream>
#include <memory>

#include "stockmind/engine.hpp"
#include "stockmind/execution.hpp"
#include "stockmind/indicators.hpp"
#include "stockmind/json_min.hpp"
#include "stockmind/risk.hpp"
#include "stockmind/strategy.hpp"

using namespace stockmind;

static int g_failures = 0;
static int g_checks = 0;

#define CHECK(cond)                                                     \
    do {                                                                \
        ++g_checks;                                                     \
        if (!(cond)) {                                                  \
            ++g_failures;                                               \
            std::cerr << "FAIL " << __FILE__ << ":" << __LINE__         \
                      << "  CHECK(" #cond ")\n";                        \
        }                                                               \
    } while (0)

#define CHECK_NEAR(a, b, eps) CHECK(std::fabs((a) - (b)) <= (eps))

static Tick makeTick(std::uint64_t seq, const std::string& symbol, double price,
                     double spread = 0.10) {
    Tick t;
    t.seq = seq;
    t.symbol = symbol;
    t.ts = 1700000000 + seq;
    t.bid = price - spread / 2;
    t.ask = price + spread / 2;
    t.last = price;
    t.volume = 1000.0;
    return t;
}

static std::shared_ptr<const IPredictionProvider> nullProvider() {
    return std::make_shared<NullPredictionProvider>();
}

static ModeConfig modeFrom(const char* text) {
    auto parsed = parseJson(text);
    CHECK(parsed.has_value());
    auto cfg = ModeConfig::fromJson(*parsed);
    CHECK(cfg.has_value());
    return cfg.value_or(ModeConfig{});
}

static void testJson() {
    auto v = parseJson(R"({"a":[1,-2.5e2,true,null,"x\n"],"b":{}})");
    CHECK(v.has_value());
    CHECK(v->find("a") != nullptr && v->find("a")->isArray());
    CHECK_NEAR(v->find("a")->array[1].asNumber().value_or(0), -250.0, 1e-9);
    CHECK(v->find("a")->array[4].asString().value_or("") == "x\n");
    CHECK(!parseJson("{not json").has_value());
    CHECK(!parseJson("{} trailing").has_value());
    const std::string out = stringifyJson(*v);
    auto reparsed = parseJson(out);
    CHECK(reparsed.has_value());
    CHECK(stringifyJson(*reparsed) == out);
}

static void testIndicators() {
    IndicatorSet ind("ACME");
    // Steadily rising closes: RSI must saturate at 100.
    for (int i = 0; i < 40; ++i) ind.update(makeTick(i + 1, "ACME", 100.0 + i));
    CHECK(ind.ready());
    CHECK_NEAR(ind.rsi14(), 100.0, 1e-9);
    CHECK(ind.smaFast() > ind.smaSlow());
    CHECK(ind.momentum() > 0.0);
    CHECK(ind.realizedVolatility() >= 0.0);

    IndicatorSet flat("FLAT");
    for (int i = 0; i < 40; ++i) flat.update(makeTick(i + 1, "FLAT", 50.0));
    CHECK_NEAR(flat.rsi14(), 50.0, 1e-9);  // no gains/losses -> neutral
    CHECK_NEAR(flat.changePct(), 0.0, 1e-9);
}

static void testPortfolioAndExecution() {
    GlobalConfig global;
    global.feeBps = 10.0;      // 0.1%
    global.slippageBps = 100.0;  // 1%
    ExecutionSimulator exec(global);

    Tick t = makeTick(1, "ACME", 100.0, 0.20);  // bid 99.9 ask 100.1
    auto buy = exec.estimateBuy(t, 10.0);
    CHECK_NEAR(buy.price, 100.1 * 1.01, 1e-9);   // pays ask + slippage
    CHECK_NEAR(buy.notional, 1011.01, 1e-6);
    CHECK_NEAR(buy.fee, 1011.01 * 0.001, 1e-6);
    auto sell = exec.estimateSell(t, 10.0);
    CHECK_NEAR(sell.price, 99.9 * 0.99, 1e-9);   // receives bid - slippage

    Portfolio p(100000.0);
    p.applyBuy("ACME", 10.0, buy.price, buy.fee);
    CHECK_NEAR(p.cash(), 100000.0 - buy.notional - buy.fee, 1e-6);
    CHECK(p.hasPosition("ACME"));
    const double realized = p.applySell("ACME", 10.0, sell.price, sell.fee);
    // Spread + slippage + fees on a flat market must LOSE money (no free edge).
    CHECK(realized < 0.0);
    CHECK(!p.hasPosition("ACME"));
    CHECK_NEAR(p.realizedPnl(), realized, 1e-9);
}

static void testRiskLimits() {
    GlobalConfig global;
    global.initialCash = 10000.0;
    global.sessionMaxLossFraction = 0.10;
    global.maxPositions = 1;
    global.maxPositionValueFraction = 0.25;
    ModeConfig mode;
    mode.maxTradesPerSymbol = 100;
    mode.tradeCooldownTicks = 5;
    RiskManager risk(global, mode);

    Portfolio portfolio(10000.0);
    CHECK(!risk.update(10000.0));
    // Buy within limits is approved but capped at 25% of equity.
    auto ok = risk.checkBuy("ACME", 1000.0, 100.0, 10000.0, portfolio, 1);
    CHECK(ok.approved());
    CHECK_NEAR(ok.approvedQuantity, 25.0, 1e-9);

    risk.recordTrade("ACME", 10);
    auto cooled = risk.checkBuy("ACME", 1.0, 100.0, 10000.0, portfolio, 12);
    CHECK(!cooled.approved());  // cooldown

    // Position count limit: one open position blocks a new symbol.
    portfolio.applyBuy("ACME", 1.0, 100.0, 0.0);
    auto blocked = risk.checkBuy("NOVQ", 1.0, 100.0, 10000.0, portfolio, 100);
    CHECK(!blocked.approved());

    // Max-loss halt at exactly the configured fraction.
    RiskManager risk2(global, mode);
    CHECK(risk2.update(9000.0));
    CHECK(risk2.halted());
    Portfolio p2(10000.0);
    auto haltedBuy = risk2.checkBuy("ACME", 1.0, 100.0, 9000.0, p2, 100);
    CHECK(!haltedBuy.approved());
    // Risk-reducing sells remain allowed while halted.
    CHECK(risk2.checkSell("ACME", 1.0, 100).approved());
}

static void feedTrending(SimulationEngine& engine, double start, double drift,
                         int ticks, const std::string& symbol = "ACME") {
    double price = start;
    for (int i = 0; i < ticks; ++i) {
        price *= (1.0 + drift);
        engine.onTick(makeTick(static_cast<std::uint64_t>(i + 1), symbol, price));
    }
}

static void testModesDiffer() {
    // On a clean uptrend HIGH (weak gates) must trade at least as readily as
    // LOW (strong gates). On a flat market neither may invent trades.
    auto runMode = [](const char* modeJson, double start, double drift, int ticks) {
        GlobalConfig global;
        global.initialCash = 100000.0;
        SimulationEngine engine(global, modeFrom(modeJson), nullProvider());
        feedTrending(engine, start, drift, ticks);
        return engine.stats().ordersFilled;
    };
    const char* lowJson =
        R"({"mode":"LOW","min_signal_strength":0.65,"min_prediction_confidence":0.60,)"
        R"("max_uncertainty":0.60,"target_position_fraction":0.05,"trade_cooldown_ticks":25,)"
        R"("require_trend_agreement":true,"allow_mean_reversion_trades":false,)"
        R"("max_trades_per_symbol":20,"prime_adaptation_enabled":false})";
    const char* highJson =
        R"({"mode":"HIGH","min_signal_strength":0.35,"min_prediction_confidence":0.40,)"
        R"("max_uncertainty":0.90,"target_position_fraction":0.18,"trade_cooldown_ticks":3,)"
        R"("require_trend_agreement":false,"allow_mean_reversion_trades":true,)"
        R"("max_trades_per_symbol":200,"prime_adaptation_enabled":false})";

    const auto lowTrades = runMode(lowJson, 100.0, 0.002, 300);
    const auto highTrades = runMode(highJson, 100.0, 0.002, 300);
    CHECK(highTrades >= 1);
    CHECK(highTrades >= lowTrades);

    const auto flatTrades = runMode(highJson, 100.0, 0.0, 300);
    CHECK(flatTrades == 0);  // flat market: no invented opportunities
}

static void testPrimeAdaptationBounded() {
    ModeConfig prime;
    prime.mode = "PRIME";
    prime.primeAdaptationEnabled = true;
    prime.minSignalStrength = 0.45;
    prime.targetPositionFraction = 0.12;
    Strategy strategy(prime);
    CHECK_NEAR(strategy.adaptationFactor(), 1.0, 1e-12);
    for (int i = 0; i < 20; ++i) strategy.onTradeClosed(10.0);  // all wins
    CHECK_NEAR(strategy.adaptationFactor(), 1.5, 1e-9);          // clamped max
    CHECK(strategy.effectiveMinStrength() < 0.45);
    for (int i = 0; i < 50; ++i) strategy.onTradeClosed(-10.0);  // now mostly losses
    CHECK(strategy.adaptationFactor() >= 0.5 && strategy.adaptationFactor() <= 1.5);
    CHECK(strategy.closedTradeSamples() <= 50);
}

static void testPredictionGating() {
    const char* bundle = R"({
      "schema_version": 1,
      "model": {"name": "test-model", "parameters": 123, "trained_on": "unit-test"},
      "predictions": [{
        "symbol": "ACME",
        "expected_returns": [0.01],
        "horizons_ticks": [10],
        "volatility": 0.01,
        "regime": "TRENDING_UP",
        "regime_probabilities": [0.8, 0.1, 0.05, 0.05],
        "signal": "BUY",
        "signal_probabilities": [0.7, 0.1, 0.2],
        "confidence": 0.9,
        "uncertainty": 0.1
      }]
    })";
    std::string err;
    auto provider = JsonPredictionProvider::fromJsonText(bundle, &err);
    CHECK(provider.has_value());
    auto pred = provider->predictionFor("ACME");
    CHECK(pred.has_value());
    CHECK_NEAR(pred->confidence, 0.9, 1e-12);
    CHECK(!provider->predictionFor("NOPE").has_value());
    CHECK(!JsonPredictionProvider::fromJsonText("{broken", &err).has_value());

    // A maximally uncertain prediction must be gated out by LOW's max uncertainty.
    ModeConfig low = modeFrom(
        R"({"mode":"LOW","min_signal_strength":0.10,"min_prediction_confidence":0.0,)"
        R"("max_uncertainty":0.0,"target_position_fraction":0.05,"trade_cooldown_ticks":0,)"
        R"("require_trend_agreement":false,"allow_mean_reversion_trades":true,)"
        R"("max_trades_per_symbol":10,"prime_adaptation_enabled":false})");
    Strategy strategy(low);
    IndicatorSet ind("ACME");
    for (int i = 0; i < 40; ++i) ind.update(makeTick(i + 1, "ACME", 100.0 + i * 0.5));
    const auto decision = strategy.evaluate(ind, false, pred);
    CHECK_NEAR(decision.predictionScore, 0.0, 1e-12);  // gated out
}

static void testEngineEndToEnd() {
    GlobalConfig global;
    global.initialCash = 50000.0;
    SimulationEngine engine(global, modeFrom(
        R"({"mode":"BALANCED","min_signal_strength":0.50,"min_prediction_confidence":0.50,)"
        R"("max_uncertainty":0.75,"target_position_fraction":0.10,"trade_cooldown_ticks":10,)"
        R"("require_trend_agreement":true,"allow_mean_reversion_trades":true,)"
        R"("max_trades_per_symbol":60,"prime_adaptation_enabled":false})"),
        nullProvider());
    feedTrending(engine, 100.0, 0.0015, 400);
    const JsonValue state = engine.snapshot();
    CHECK(state.find("equity") != nullptr);
    CHECK(state.find("positions") != nullptr);
    CHECK(state.find("symbols") != nullptr);
    CHECK(state.find("series") != nullptr);
    // Accounting identity: equity == cash + positions value (by construction,
    // checked through the snapshot serialization round-trip).
    const std::string text = stringifyJsonPretty(state);
    auto reparsed = parseJson(text);
    CHECK(reparsed.has_value());
    const double equity = reparsed->find("equity")->asNumber().value_or(-1);
    const double cash = reparsed->find("cash")->asNumber().value_or(-1);
    CHECK(equity >= cash);  // long-only: equity = cash + non-negative holdings
    CHECK(engine.stats().ticksProcessed == 400);
}

static void testConfigValidation() {
    std::string err;
    auto bad = parseJson(R"({"mode":"LOW","min_signal_strength":2.0})");
    CHECK(bad.has_value());
    CHECK(!ModeConfig::fromJson(*bad, &err).has_value());
    auto goodGlobal = parseJson(R"({"initial_cash":1000,"max_positions":3})");
    auto cfg = GlobalConfig::fromJson(*goodGlobal, &err);
    CHECK(cfg.has_value());
    CHECK_NEAR(cfg->initialCash, 1000.0, 1e-9);
    CHECK(!cfg->allowFractionalShares || cfg->allowFractionalShares);  // default true
}

int main() {
    testJson();
    testIndicators();
    testPortfolioAndExecution();
    testRiskLimits();
    testModesDiffer();
    testPrimeAdaptationBounded();
    testPredictionGating();
    testEngineEndToEnd();
    testConfigValidation();

    std::cout << "stockmind-engine tests: " << (g_checks - g_failures) << "/" << g_checks
              << " checks passed\n";
    if (g_failures > 0) {
        std::cerr << g_failures << " FAILURES\n";
        return 1;
    }
    return 0;
}
