// stockmind-engine CLI: Tick v1 JSONL in, simulation state (state v1) out.
//
//   stockmind-engine [--ticks ticks.jsonl] [--mode configs/modes/balanced.json]
//                    [--global configs/global.json] [--predictions predictions.json]
//                    [--out state.json]
//
// Ticks default to stdin; state defaults to stdout. Diagnostics go to stderr.

#include <cstdint>
#include <fstream>
#include <iostream>
#include <map>
#include <memory>
#include <optional>
#include <sstream>
#include <string>

#include "stockmind/engine.hpp"
#include "stockmind/inference.hpp"

namespace {

std::optional<std::string> readFile(const std::string& path) {
    std::ifstream in(path);
    if (!in) return std::nullopt;
    std::ostringstream ss;
    ss << in.rdbuf();
    return ss.str();
}

std::string readAllStdin() {
    std::ostringstream ss;
    ss << std::cin.rdbuf();
    return ss.str();
}

std::optional<stockmind::Tick> tickFromJson(const stockmind::JsonValue& j) {
    const auto* seq = j.find("seq");
    const auto* symbol = j.find("symbol");
    const auto* ts = j.find("ts");
    const auto* bid = j.find("bid");
    const auto* ask = j.find("ask");
    const auto* last = j.find("last");
    const auto* volume = j.find("volume");
    if (!seq || !symbol || !ts || !bid || !ask || !last || !volume) return std::nullopt;
    auto seqV = seq->asInt();
    auto tsV = ts->asInt();
    auto symV = symbol->asString();
    auto bidV = bid->asNumber();
    auto askV = ask->asNumber();
    auto lastV = last->asNumber();
    auto volV = volume->asNumber();
    if (!seqV || !tsV || !symV || !bidV || !askV || !lastV || !volV) return std::nullopt;
    stockmind::Tick t;
    t.seq = static_cast<std::uint64_t>(*seqV);
    t.symbol = *symV;
    t.ts = static_cast<std::uint64_t>(*tsV);
    t.bid = *bidV;
    t.ask = *askV;
    t.last = *lastV;
    t.volume = *volV;
    return t;
}

void usage() {
    std::cerr
        << "usage: stockmind-engine [--ticks FILE|-] [--mode FILE] [--global FILE]\n"
           "                        [--predictions FILE] [--out FILE]\n";
}

}  // namespace

int main(int argc, char** argv) {
    std::map<std::string, std::string> opts;
    for (int i = 1; i < argc; ++i) {
        std::string arg = argv[i];
        if (arg.rfind("--", 0) == 0) {
            std::string value;
            auto eq = arg.find('=');
            if (eq != std::string::npos) {
                value = arg.substr(eq + 1);
                arg = arg.substr(0, eq);
            } else if (i + 1 < argc) {
                value = argv[++i];
            }
            opts[arg] = value;
        } else {
            std::cerr << "unexpected argument: " << arg << "\n";
            usage();
            return 1;
        }
    }

    stockmind::GlobalConfig global;
    if (opts.count("--global")) {
        auto text = readFile(opts["--global"]);
        if (!text) {
            std::cerr << "cannot read global config: " << opts["--global"] << "\n";
            return 1;
        }
        std::string err;
        auto parsed = stockmind::parseJson(*text);
        auto cfg = parsed ? stockmind::GlobalConfig::fromJson(*parsed, &err) : std::nullopt;
        if (!cfg) {
            std::cerr << "invalid global config: " << err << "\n";
            return 1;
        }
        global = *cfg;
    }

    stockmind::ModeConfig mode = stockmind::ModeConfig::balancedDefault();
    if (opts.count("--mode")) {
        auto text = readFile(opts["--mode"]);
        if (!text) {
            std::cerr << "cannot read mode config: " << opts["--mode"] << "\n";
            return 1;
        }
        std::string err;
        auto parsed = stockmind::parseJson(*text);
        auto cfg = parsed ? stockmind::ModeConfig::fromJson(*parsed, &err) : std::nullopt;
        if (!cfg) {
            std::cerr << "invalid mode config: " << err << "\n";
            return 1;
        }
        mode = *cfg;
    }

    std::shared_ptr<const stockmind::IPredictionProvider> provider =
        std::make_shared<stockmind::NullPredictionProvider>();
    if (opts.count("--predictions")) {
        auto text = readFile(opts["--predictions"]);
        if (!text) {
            std::cerr << "cannot read predictions: " << opts["--predictions"] << "\n";
            return 1;
        }
        std::string err;
        auto parsedProvider = stockmind::JsonPredictionProvider::fromJsonText(*text, &err);
        if (!parsedProvider) {
            std::cerr << "invalid predictions bundle: " << err << "\n";
            return 1;
        }
        provider = std::make_shared<stockmind::JsonPredictionProvider>(std::move(*parsedProvider));
    }

    std::string tickText;
    if (opts.count("--ticks") && opts["--ticks"] != "-") {
        auto text = readFile(opts["--ticks"]);
        if (!text) {
            std::cerr << "cannot read ticks: " << opts["--ticks"] << "\n";
            return 1;
        }
        tickText = std::move(*text);
    } else {
        tickText = readAllStdin();
    }

    stockmind::SimulationEngine engine(global, mode, provider);
    std::uint64_t badLines = 0;
    std::istringstream lines(tickText);
    std::string line;
    while (std::getline(lines, line)) {
        if (line.empty()) continue;
        auto parsed = stockmind::parseJson(line);
        if (!parsed) {
            ++badLines;
            continue;
        }
        auto tick = tickFromJson(*parsed);
        if (!tick) {
            ++badLines;
            continue;
        }
        engine.onTick(*tick);
    }

    const std::string stateJson = stockmind::stringifyJsonPretty(engine.snapshot());
    if (opts.count("--out")) {
        std::ofstream out(opts["--out"]);
        if (!out) {
            std::cerr << "cannot write state: " << opts["--out"] << "\n";
            return 1;
        }
        out << stateJson;
    } else {
        std::cout << stateJson;
    }

    const auto& stats = engine.stats();
    std::cerr << "{\"ticks_processed\":" << stats.ticksProcessed
              << ",\"orders_filled\":" << stats.ordersFilled
              << ",\"orders_rejected\":" << stats.ordersRejected
              << ",\"bad_tick_lines\":" << badLines
              << ",\"mode\":\"" << mode.mode << "\"}\n";
    return 0;
}
