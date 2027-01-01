#include "stockmind/json_min.hpp"

#include <cctype>
#include <cmath>
#include <cstdio>
#include <cstdlib>

namespace stockmind {
namespace {

struct Parser {
    const std::string& text;
    std::size_t pos = 0;
    JsonParseError* error;

    bool fail(const std::string& message) {
        if (error != nullptr) {
            error->message = message;
            error->position = pos;
        }
        return false;
    }

    void skipWs() {
        while (pos < text.size()) {
            char c = text[pos];
            if (c == ' ' || c == '\t' || c == '\n' || c == '\r') {
                ++pos;
            } else {
                break;
            }
        }
    }

    char peek() const { return pos < text.size() ? text[pos] : '\0'; }

    bool consume(char c) {
        if (peek() == c) {
            ++pos;
            return true;
        }
        return false;
    }

    bool parseValue(JsonValue& out) {
        skipWs();
        char c = peek();
        if (c == '{') return parseObject(out);
        if (c == '[') return parseArray(out);
        if (c == '"') {
            std::string s;
            if (!parseString(s)) return false;
            out = JsonValue::fromString(std::move(s));
            return true;
        }
        if (c == 't') return parseLiteral("true", JsonValue::fromBool(true), out);
        if (c == 'f') return parseLiteral("false", JsonValue::fromBool(false), out);
        if (c == 'n') return parseLiteral("null", JsonValue::null(), out);
        if (c == '-' || (c >= '0' && c <= '9')) return parseNumber(out);
        return fail(std::string("unexpected character at position ") + std::to_string(pos));
    }

    bool parseLiteral(const char* lit, JsonValue value, JsonValue& out) {
        std::size_t len = std::char_traits<char>::length(lit);
        if (text.compare(pos, len, lit) != 0) return fail("invalid literal");
        pos += len;
        out = std::move(value);
        return true;
    }

    bool parseObject(JsonValue& out) {
        ++pos;  // '{'
        out = JsonValue::makeObject();
        skipWs();
        if (consume('}')) return true;
        while (true) {
            skipWs();
            std::string key;
            if (!parseString(key)) return false;
            skipWs();
            if (!consume(':')) return fail("expected ':' in object");
            JsonValue val;
            if (!parseValue(val)) return false;
            out.set(key, std::move(val));
            skipWs();
            if (consume(',')) continue;
            if (consume('}')) return true;
            return fail("expected ',' or '}' in object");
        }
    }

    bool parseArray(JsonValue& out) {
        ++pos;  // '['
        out = JsonValue::makeArray();
        skipWs();
        if (consume(']')) return true;
        while (true) {
            JsonValue val;
            if (!parseValue(val)) return false;
            out.push(std::move(val));
            skipWs();
            if (consume(',')) continue;
            if (consume(']')) return true;
            return fail("expected ',' or ']' in array");
        }
    }

    bool parseHex4(unsigned& code) {
        if (pos + 4 > text.size()) return fail("truncated \\u escape");
        code = 0;
        for (int i = 0; i < 4; ++i) {
            char c = text[pos++];
            code <<= 4;
            if (c >= '0' && c <= '9') code += static_cast<unsigned>(c - '0');
            else if (c >= 'a' && c <= 'f') code += static_cast<unsigned>(c - 'a' + 10);
            else if (c >= 'A' && c <= 'F') code += static_cast<unsigned>(c - 'A' + 10);
            else return fail("invalid hex digit in \\u escape");
        }
        return true;
    }

    void appendUtf8(std::string& out, unsigned cp) {
        if (cp < 0x80) {
            out.push_back(static_cast<char>(cp));
        } else if (cp < 0x800) {
            out.push_back(static_cast<char>(0xC0 | (cp >> 6)));
            out.push_back(static_cast<char>(0x80 | (cp & 0x3F)));
        } else if (cp < 0x10000) {
            out.push_back(static_cast<char>(0xE0 | (cp >> 12)));
            out.push_back(static_cast<char>(0x80 | ((cp >> 6) & 0x3F)));
            out.push_back(static_cast<char>(0x80 | (cp & 0x3F)));
        } else {
            out.push_back(static_cast<char>(0xF0 | (cp >> 18)));
            out.push_back(static_cast<char>(0x80 | ((cp >> 12) & 0x3F)));
            out.push_back(static_cast<char>(0x80 | ((cp >> 6) & 0x3F)));
            out.push_back(static_cast<char>(0x80 | (cp & 0x3F)));
        }
    }

    bool parseString(std::string& out) {
        if (!consume('"')) return fail("expected string");
        out.clear();
        while (pos < text.size()) {
            char c = text[pos++];
            if (c == '"') return true;
            if (c == '\\') {
                if (pos >= text.size()) return fail("unterminated escape");
                char e = text[pos++];
                switch (e) {
                    case '"': out.push_back('"'); break;
                    case '\\': out.push_back('\\'); break;
                    case '/': out.push_back('/'); break;
                    case 'b': out.push_back('\b'); break;
                    case 'f': out.push_back('\f'); break;
                    case 'n': out.push_back('\n'); break;
                    case 'r': out.push_back('\r'); break;
                    case 't': out.push_back('\t'); break;
                    case 'u': {
                        unsigned cp = 0;
                        if (!parseHex4(cp)) return false;
                        if (cp >= 0xD800 && cp <= 0xDBFF) {
                            // High surrogate: try to pair with a following low surrogate.
                            std::size_t save = pos;
                            if (pos + 1 < text.size() && text[pos] == '\\' && text[pos + 1] == 'u') {
                                pos += 2;
                                unsigned lo = 0;
                                if (parseHex4(lo) && lo >= 0xDC00 && lo <= 0xDFFF) {
                                    cp = 0x10000 + ((cp - 0xD800) << 10) + (lo - 0xDC00);
                                } else {
                                    pos = save;
                                    cp = 0xFFFD;
                                }
                            } else {
                                cp = 0xFFFD;
                            }
                        } else if (cp >= 0xDC00 && cp <= 0xDFFF) {
                            cp = 0xFFFD;
                        }
                        appendUtf8(out, cp);
                        break;
                    }
                    default: return fail("invalid escape sequence");
                }
            } else {
                out.push_back(c);
            }
        }
        return fail("unterminated string");
    }

    bool parseNumber(JsonValue& out) {
        std::size_t start = pos;
        consume('-');
        if (!std::isdigit(static_cast<unsigned char>(peek()))) return fail("invalid number");
        while (std::isdigit(static_cast<unsigned char>(peek()))) ++pos;
        if (consume('.')) {
            if (!std::isdigit(static_cast<unsigned char>(peek()))) return fail("invalid number");
            while (std::isdigit(static_cast<unsigned char>(peek()))) ++pos;
        }
        if (peek() == 'e' || peek() == 'E') {
            ++pos;
            if (peek() == '+' || peek() == '-') ++pos;
            if (!std::isdigit(static_cast<unsigned char>(peek()))) return fail("invalid number");
            while (std::isdigit(static_cast<unsigned char>(peek()))) ++pos;
        }
        std::string slice = text.substr(start, pos - start);
        char* end = nullptr;
        double v = std::strtod(slice.c_str(), &end);
        if (end == slice.c_str() || *end != '\0') return fail("invalid number");
        out = JsonValue::fromNumber(v);
        return true;
    }
};

void writeEscaped(const std::string& s, std::string& out) {
    out.push_back('"');
    for (char c : s) {
        switch (c) {
            case '"': out += "\\\""; break;
            case '\\': out += "\\\\"; break;
            case '\b': out += "\\b"; break;
            case '\f': out += "\\f"; break;
            case '\n': out += "\\n"; break;
            case '\r': out += "\\r"; break;
            case '\t': out += "\\t"; break;
            default:
                if (static_cast<unsigned char>(c) < 0x20) {
                    char buf[8];
                    std::snprintf(buf, sizeof(buf), "\\u%04x", c);
                    out += buf;
                } else {
                    out.push_back(c);
                }
        }
    }
    out.push_back('"');
}

void writeValue(const JsonValue& v, std::string& out, bool pretty, int level) {
    auto pad = [&](int lvl) { out.append(static_cast<std::size_t>(lvl) * 2, ' '); };
    switch (v.type) {
        case JsonValue::Type::Null: out += "null"; break;
        case JsonValue::Type::Bool: out += v.boolean ? "true" : "false"; break;
        case JsonValue::Type::Number: out += formatNumber(v.number); break;
        case JsonValue::Type::String: writeEscaped(v.str, out); break;
        case JsonValue::Type::Array: {
            if (v.array.empty()) { out += "[]"; break; }
            out += "[";
            for (std::size_t i = 0; i < v.array.size(); ++i) {
                if (i > 0) out += ",";
                if (pretty) { out += "\n"; pad(level + 1); }
                writeValue(v.array[i], out, pretty, level + 1);
            }
            if (pretty) { out += "\n"; pad(level); }
            out += "]";
            break;
        }
        case JsonValue::Type::Object: {
            if (v.object.empty()) { out += "{}"; break; }
            out += "{";
            for (std::size_t i = 0; i < v.object.size(); ++i) {
                if (i > 0) out += ",";
                if (pretty) { out += "\n"; pad(level + 1); }
                writeEscaped(v.object[i].first, out);
                out += pretty ? ": " : ":";
                writeValue(v.object[i].second, out, pretty, level + 1);
            }
            if (pretty) { out += "\n"; pad(level); }
            out += "}";
            break;
        }
    }
}

}  // namespace

std::optional<JsonValue> parseJson(const std::string& text, JsonParseError* error) {
    Parser parser{text, 0, error};
    JsonValue out;
    if (!parser.parseValue(out)) return std::nullopt;
    parser.skipWs();
    if (parser.pos != text.size()) {
        if (error != nullptr) {
            error->message = "trailing characters after JSON value";
            error->position = parser.pos;
        }
        return std::nullopt;
    }
    return out;
}

std::string stringifyJson(const JsonValue& value) {
    std::string out;
    writeValue(value, out, false, 0);
    return out;
}

std::string stringifyJsonPretty(const JsonValue& value, int /*indent*/) {
    std::string out;
    writeValue(value, out, true, 0);
    out.push_back('\n');
    return out;
}

std::string jsonEscape(const std::string& s) {
    std::string out;
    writeEscaped(s, out);
    return out;
}

std::string formatNumber(double v) {
    if (!std::isfinite(v)) return "0";
    if (v == 0.0) return "0";
    char buf[64];
    // %.10g keeps integers tidy and is plenty for prices/P&L in state output.
    std::snprintf(buf, sizeof(buf), "%.10g", v);
    return buf;
}

}  // namespace stockmind
