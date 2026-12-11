#pragma once

#include <string>
#include <vector>

#include "config.hpp"
#include "network.hpp"

namespace savesync {

struct GameSyncItem {
    GameEntry entry;
    bool localExists = false;
    std::string localHash;
    std::string localTimestamp;
    CloudStatusResult cloudStatus;
    std::string lastActionMessage;
};

class SyncManager {
public:
    explicit SyncManager(AppConfig config);

    const std::vector<GameSyncItem>& items() const { return items_; }

    void refreshAll(NetworkClient& net);
    void refreshOne(size_t index, NetworkClient& net);

    bool smartSync(size_t index, NetworkClient& net, std::string& outLog);
    bool forceUpload(size_t index, NetworkClient& net, std::string& outLog);
    bool forceDownload(size_t index, NetworkClient& net, std::string& outLog);

    static const char* stateLabel(CloudSyncState state);

private:
    bool prepareLocalZip(size_t index, std::string& outZipPath, std::string& outError);

    AppConfig config_;
    std::vector<GameSyncItem> items_;
};

}  // namespace savesync
