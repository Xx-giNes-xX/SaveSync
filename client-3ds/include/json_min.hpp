#pragma once

#include <map>
#include <string>
#include <vector>

namespace savesync {

struct JsonValue {
    enum class Type { Null, Bool, Number, String, Array, Object };

    Type type = Type::Null;
    bool boolVal = false;
    double numVal = 0.0;
    std::string strVal;
    std::vector<JsonValue> arrVal;
    std::map<std::string, JsonValue> objVal;

    bool isNull() const { return type == Type::Null; }
    bool isBool() const { return type == Type::Bool; }
    bool isString() const { return type == Type::String; }
    bool isArray() const { return type == Type::Array; }
    bool isObject() const { return type == Type::Object; }

    std::string asString(const std::string& fallback = "") const {
        return type == Type::String ? strVal : fallback;
    }

    bool asBool(bool fallback = false) const {
        return type == Type::Bool ? boolVal : fallback;
    }

    const JsonValue* get(const std::string& key) const {
        if (type != Type::Object) return nullptr;
        auto it = objVal.find(key);
        return it == objVal.end() ? nullptr : &it->second;
    }

    std::string getString(const std::string& key, const std::string& fallback = "") const {
        const JsonValue* v = get(key);
        return v ? v->asString(fallback) : fallback;
    }

    bool getBool(const std::string& key, bool fallback = false) const {
        const JsonValue* v = get(key);
        return v ? v->asBool(fallback) : fallback;
    }
};

bool parseJson(const std::string& input, JsonValue& out, std::string& err);

}  // namespace savesync
