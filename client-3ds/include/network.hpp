#pragma once

#include <string>

#include "config.hpp"

namespace savesync {

enum class CloudSyncState {
    Unknown,
    InSync,
    DownloadAvailable,
    UploadRecommended,
    NotOnServer,
    Conflict,
    Error
};

struct CloudStatusResult {
    CloudSyncState state = CloudSyncState::Unknown;
    bool existsOnServer = false;
    bool cloudNewer = false;
    std::string serverTimestamp;
    std::string serverSha256;
    std::string serverDevice;
    std::string errorMessage;
};

class NetworkClient {
public:
    NetworkClient();
    ~NetworkClient();

    CloudStatusResult fetchStatus(
        const AppConfig& config,
        const std::string& gameId,
        const std::string& localHash,
        const std::string& localTimestamp);

    bool uploadSave(
        const AppConfig& config,
        const GameEntry& game,
        const std::string& zipPath,
        const std::string& sha256Hex,
        const std::string& localTimestamp,
        std::string& outError);

    bool downloadSave(
        const AppConfig& config,
        const std::string& gameId,
        const std::string& outZipPath,
        std::string& outExpectedSha256,
        std::string& outError);
};

}  // namespace savesync
