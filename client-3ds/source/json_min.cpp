#include "json_min.hpp"

#include <cctype>
#include <cstdlib>

namespace savesync {

namespace {

class Parser {
public:
    explicit Parser(const std::string& s) : s_(s) {}

    bool parse(JsonValue& out, std::string& err) {
        skipWs();
        if (!parseValue(out, err)) return false;
        skipWs();
        if (pos_ != s_.size()) {
            err = "Unexpected trailing characters in JSON";
            return false;
        }
        return true;
    }

private:
    const std::string& s_;
    size_t pos_ = 0;

    void skipWs() {
        while (pos_ < s_.size() && std::isspace(static_cast<unsigned char>(s_[pos_]))) {
            ++pos_;
        }
    }

    bool match(char expected) {
        skipWs();
        if (pos_ < s_.size() && s_[pos_] == expected) {
            ++pos_;
            return true;
        }
        return false;
    }

    bool parseValue(JsonValue& out, std::string& err) {
        skipWs();
        if (pos_ >= s_.size()) {
            err = "Unexpected end of JSON";
            return false;
        }
        char c = s_[pos_];
        if (c == '{') return parseObject(out, err);
        if (c == '[') return parseArray(out, err);
        if (c == '"') {
            out = JsonValue{};
            out.type = JsonValue::Type::String;
            return parseString(out.strVal, err);
        }
        if (c == 't' && s_.compare(pos_, 4, "true") == 0) {
            pos_ += 4;
            out = JsonValue{};
            out.type = JsonValue::Type::Bool;
            out.boolVal = true;
            return true;
        }
        if (c == 'f' && s_.compare(pos_, 5, "false") == 0) {
            pos_ += 5;
            out = JsonValue{};
            out.type = JsonValue::Type::Bool;
            out.boolVal = false;
            return true;
        }
        if (c == 'n' && s_.compare(pos_, 4, "null") == 0) {
            pos_ += 4;
            out = JsonValue{};
            out.type = JsonValue::Type::Null;
            return true;
        }
        if (c == '-' || std::isdigit(static_cast<unsigned char>(c))) {
            return parseNumber(out, err);
        }
        err = std::string("Unexpected JSON token at position ") + std::to_string(pos_);
        return false;
    }

    bool parseString(std::string& out, std::string& err) {
        if (s_[pos_] != '"') {
            err = "Expected '\"'";
            return false;
        }
        ++pos_;
        out.clear();
        while (pos_ < s_.size()) {
            char c = s_[pos_++];
            if (c == '"') return true;
            if (c == '\\') {
                if (pos_ >= s_.size()) {
                    err = "Unterminated string escape";
                    return false;
                }
                char esc = s_[pos_++];
                switch (esc) {
                    case '"': out.push_back('"'); break;
                    case '\\': out.push_back('\\'); break;
                    case '/': out.push_back('/'); break;
                    case 'b': out.push_back('\b'); break;
                    case 'f': out.push_back('\f'); break;
                    case 'n': out.push_back('\n'); break;
                    case 'r': out.push_back('\r'); break;
                    case 't': out.push_back('\t'); break;
                    case 'u':
                        if (pos_ + 4 > s_.size()) {
                            err = "Invalid unicode escape";
                            return false;
                        }
                        pos_ += 4;
                        out.push_back('?');
                        break;
                    default:
                        err = "Unknown string escape";
                        return false;
                }
            } else {
                out.push_back(c);
            }
        }
        err = "Unterminated JSON string";
        return false;
    }

    bool parseNumber(JsonValue& out, std::string& err) {
        const char* start = s_.c_str() + pos_;
        char* endPtr = nullptr;
        double val = std::strtod(start, &endPtr);
        if (endPtr == start) {
            err = "Invalid JSON number";
            return false;
        }
        pos_ = static_cast<size_t>(endPtr - s_.c_str());
        out = JsonValue{};
        out.type = JsonValue::Type::Number;
        out.numVal = val;
        return true;
    }

    bool parseArray(JsonValue& out, std::string& err) {
        ++pos_;
        out = JsonValue{};
        out.type = JsonValue::Type::Array;
        if (match(']')) return true;

        while (true) {
            JsonValue elem;
            if (!parseValue(elem, err)) return false;
            out.arrVal.push_back(std::move(elem));
            if (match(']')) return true;
            if (!match(',')) {
                err = "Expected ',' or ']' in array";
                return false;
            }
        }
    }

    bool parseObject(JsonValue& out, std::string& err) {
        ++pos_;
        out = JsonValue{};
        out.type = JsonValue::Type::Object;
        if (match('}')) return true;

        while (true) {
            skipWs();
            std::string key;
            if (pos_ >= s_.size() || s_[pos_] != '"') {
                err = "Expected object key string";
                return false;
            }
            if (!parseString(key, err)) return false;
            if (!match(':')) {
                err = "Expected ':' after object key";
                return false;
            }
            JsonValue val;
            if (!parseValue(val, err)) return false;
            out.objVal[key] = std::move(val);
            if (match('}')) return true;
            if (!match(',')) {
                err = "Expected ',' or '}' in object";
                return false;
            }
        }
    }
};

}  // namespace

bool parseJson(const std::string& input, JsonValue& out, std::string& err) {
    Parser parser(input);
    return parser.parse(out, err);
}

}  // namespace savesync
