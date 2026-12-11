#pragma once

#include <string>
#include <vector>

namespace savesync {

struct GameEntry {
    std::string gameId;
    std::string name;
    std::string platform;
    std::string localPath;
};

struct AppConfig {
    std::string serverUrl;
    std::string apiKey;
    std::string deviceId = "n3ds-xl";
    bool verifyTls = true;
    std::string caCertPath = "sdmc:/3ds/SaveSync/cacert.pem";
    std::vector<GameEntry> games;
};

constexpr const char* kConfigPath = "sdmc:/3ds/SaveSync/config.json";
constexpr const char* kTempDir = "sdmc:/3ds/SaveSync/tmp";

bool loadConfig(const std::string& path, AppConfig& outConfig, std::string& outError);

}  // namespace savesync
