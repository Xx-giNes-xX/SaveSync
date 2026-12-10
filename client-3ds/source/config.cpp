#include "config.hpp"

#include <cstdio>
#include <string>

#include "json_min.hpp"

namespace savesync {

bool loadConfig(const std::string& path, AppConfig& outConfig, std::string& outError) {
    FILE* f = std::fopen(path.c_str(), "rb");
    if (!f) {
        outError = "Cannot open config file: " + path;
        return false;
    }

    std::fseek(f, 0, SEEK_END);
    long size = std::ftell(f);
    std::fseek(f, 0, SEEK_SET);
    if (size <= 0 || size > 1024 * 1024) {
        std::fclose(f);
        outError = "Config file is empty or too large";
        return false;
    }

    std::string raw(static_cast<size_t>(size), '\0');
    size_t readBytes = std::fread(&raw[0], 1, static_cast<size_t>(size), f);
    std::fclose(f);
    raw.resize(readBytes);

    JsonValue root;
    if (!parseJson(raw, root, outError) || !root.isObject()) {
        if (outError.empty()) outError = "Root config JSON must be an object";
        return false;
    }

    outConfig = AppConfig{};
    outConfig.serverUrl = root.getString("server_url");
    while (!outConfig.serverUrl.empty() && outConfig.serverUrl.back() == '/') {
        outConfig.serverUrl.pop_back();
    }
    outConfig.apiKey = root.getString("api_key");
    outConfig.deviceId = root.getString("device_id", "n3ds-xl");
    outConfig.verifyTls = root.getBool("verify_tls", true);
    outConfig.caCertPath = root.getString("ca_cert_path", "sdmc:/3ds/SaveSync/cacert.pem");

    if (outConfig.serverUrl.empty() || outConfig.apiKey.empty()) {
        outError = "server_url and api_key are required in config.json";
        return false;
    }

    const JsonValue* gamesNode = root.get("games");
    if (!gamesNode || !gamesNode->isArray()) {
        outError = "games array is required in config.json";
        return false;
    }

    for (const JsonValue& g : gamesNode->arrVal) {
        if (!g.isObject()) continue;
        GameEntry entry;
        entry.gameId = g.getString("game_id");
        entry.name = g.getString("name", entry.gameId);
        entry.platform = g.getString("platform", "3ds");
        entry.localPath = g.getString("local_path");
        if (!entry.gameId.empty() && !entry.localPath.empty()) {
            outConfig.games.push_back(std::move(entry));
        }
    }

    if (outConfig.games.empty()) {
        outError = "No valid game entries found in config.json";
        return false;
    }

    return true;
}

}  // namespace savesync
