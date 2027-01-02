#pragma once

// Minimal JSON value, parser and writer for STOCKMIND AI.
//
// The engine hot path avoids external dependencies (no network fetch at
// build time). This module implements the RFC 8259 subset needed by Tick v1,
// mode/global configs and prediction bundles: objects, arrays, strings,
// numbers, booleans, null. Numbers are IEEE-754 doubles; the writer emits
// round-trip-safe formatting via std::to_chars where available through a
// helper, falling back to snprintf precision.

#include <cstdint>
#include <optional>
#include <string>
#include <utility>
#include <vector>

namespace stockmind {

struct JsonValue {
    enum class Type { Null, Bool, Number, String, Array, Object };

    Type type = Type::Null;
    bool boolean = false;
    double number = 0.0;
    std::string str;
    std::vector<JsonValue> array;
    std::vector<std::pair<std::string, JsonValue>> object;

    static JsonValue null() { return JsonValue{}; }
    static JsonValue fromBool(bool b) {
        JsonValue v; v.type = Type::Bool; v.boolean = b; return v;
    }
    static JsonValue fromNumber(double n) {
        JsonValue v; v.type = Type::Number; v.number = n; return v;
    }
    static JsonValue fromString(std::string s) {
        JsonValue v; v.type = Type::String; v.str = std::move(s); return v;
    }
    static JsonValue makeArray() {
        JsonValue v; v.type = Type::Array; return v;
    }
    static JsonValue makeObject() {
        JsonValue v; v.type = Type::Object; return v;
    }

    bool isObject() const { return type == Type::Object; }
    bool isArray() const { return type == Type::Array; }
    bool isNumber() const { return type == Type::Number; }
    bool isString() const { return type == Type::String; }
    bool isBool() const { return type == Type::Bool; }

    const JsonValue* find(const std::string& key) const {
        if (type != Type::Object) return nullptr;
        for (const auto& [k, v] : object) {
            if (k == key) return &v;
        }
        return nullptr;
    }

    std::optional<double> asNumber() const {
        if (type == Type::Number) return number;
        return std::nullopt;
    }
    std::optional<std::int64_t> asInt() const {
        if (type == Type::Number) return static_cast<std::int64_t>(number);
        return std::nullopt;
    }
    std::optional<std::string> asString() const {
        if (type == Type::String) return str;
        return std::nullopt;
    }
    std::optional<bool> asBool() const {
        if (type == Type::Bool) return boolean;
        return std::nullopt;
    }

    void set(const std::string& key, JsonValue value) {
        for (auto& [k, v] : object) {
            if (k == key) { v = std::move(value); return; }
        }
        object.emplace_back(key, std::move(value));
    }

    void push(JsonValue value) { array.push_back(std::move(value)); }
};

struct JsonParseError {
    std::string message;
    std::size_t position = 0;
};

// Parse a complete JSON document; trailing non-whitespace is an error.
std::optional<JsonValue> parseJson(const std::string& text, JsonParseError* error = nullptr);

// Serialize with no insignificant whitespace.
std::string stringifyJson(const JsonValue& value);

// Serialize with 2-space indentation (for state.json / configs).
std::string stringifyJsonPretty(const JsonValue& value, int indent = 2);

std::string jsonEscape(const std::string& s);
std::string formatNumber(double v);

}  // namespace stockmind
