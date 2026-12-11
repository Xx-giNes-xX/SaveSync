#include "sync_manager.hpp"

#include <cstdio>

#include "zip_utils.hpp"

namespace savesync {

SyncManager::SyncManager(AppConfig config) : config_(std::move(config)) {
    for (const GameEntry& g : config_.games) {
        GameSyncItem item;
        item.entry = g;
        items_.push_back(std::move(item));
    }
}

const char* SyncManager::stateLabel(CloudSyncState state) {
    switch (state) {
        case CloudSyncState::InSync: return "SINCRONIZADO";
        case CloudSyncState::DownloadAvailable: return "DESCARGAR";
        case CloudSyncState::UploadRecommended: return "SUBIR";
        case CloudSyncState::NotOnServer: return "SOLO LOCAL";
        case CloudSyncState::Conflict: return "CONFLICTO";
        case CloudSyncState::Error: return "ERROR";
        default: return "DESCONOCIDO";
    }
}

bool SyncManager::prepareLocalZip(size_t index, std::string& outZipPath, std::string& outError) {
    GameSyncItem& item = items_[index];
    item.localExists = pathExists(item.entry.localPath);
    item.localHash.clear();
    item.localTimestamp.clear();

    if (!item.localExists) {
        return true;
    }

    ensureDirectoryRecursive(kTempDir);
    outZipPath = std::string(kTempDir) + "/" + item.entry.gameId + ".zip";
    if (!zipLocalSave(item.entry.localPath, outZipPath, outError)) {
        return false;
    }

    if (!computeFileSha256(outZipPath, item.localHash, outError)) {
        return false;
    }

    item.localTimestamp = getLatestUtcTimestamp(item.entry.localPath);
    return true;
}

void SyncManager::refreshOne(size_t index, NetworkClient& net) {
    if (index >= items_.size()) return;
    GameSyncItem& item = items_[index];

    std::string zipPath;
    std::string err;
    if (!prepareLocalZip(index, zipPath, err)) {
        item.cloudStatus.state = CloudSyncState::Error;
        item.cloudStatus.errorMessage = err;
        item.lastActionMessage = err;
        return;
    }

    item.cloudStatus = net.fetchStatus(
        config_,
        item.entry.gameId,
        item.localHash,
        item.localTimestamp);
}

void SyncManager::refreshAll(NetworkClient& net) {
    for (size_t i = 0; i < items_.size(); ++i) {
        refreshOne(i, net);
    }
}

bool SyncManager::smartSync(size_t index, NetworkClient& net, std::string& outLog) {
    if (index >= items_.size()) return false;
    refreshOne(index, net);
    const GameSyncItem& item = items_[index];

    switch (item.cloudStatus.state) {
        case CloudSyncState::InSync:
            outLog = item.entry.gameId + ": ya esta sincronizado.";
            return true;
        case CloudSyncState::DownloadAvailable:
            return forceDownload(index, net, outLog);
        case CloudSyncState::UploadRecommended:
        case CloudSyncState::NotOnServer:
            if (!item.localExists) {
                outLog = item.entry.gameId + ": no existe ni en SD ni en nube.";
                return false;
            }
            return forceUpload(index, net, outLog);
        case CloudSyncState::Conflict:
            outLog = item.entry.gameId + ": conflicto. Usa X (subir) o Y (descargar).";
            return false;
        default:
            outLog = item.entry.gameId + ": " + item.cloudStatus.errorMessage;
            return false;
    }
}

bool SyncManager::forceUpload(size_t index, NetworkClient& net, std::string& outLog) {
    if (index >= items_.size()) return false;
    GameSyncItem& item = items_[index];

    std::string zipPath;
    std::string err;
    if (!prepareLocalZip(index, zipPath, err)) {
        outLog = "Error empaquetando: " + err;
        return false;
    }
    if (!item.localExists) {
        outLog = "No existe partida local en: " + item.entry.localPath;
        return false;
    }

    if (!net.uploadSave(config_, item.entry, zipPath, item.localHash, item.localTimestamp, err)) {
        outLog = "Error subiendo: " + err;
        return false;
    }

    refreshOne(index, net);
    outLog = item.entry.gameId + ": subida completada (" + item.localHash.substr(0, 8) + ")";
    item.lastActionMessage = outLog;
    return true;
}

bool SyncManager::forceDownload(size_t index, NetworkClient& net, std::string& outLog) {
    if (index >= items_.size()) return false;
    GameSyncItem& item = items_[index];

    ensureDirectoryRecursive(kTempDir);
    std::string zipPath = std::string(kTempDir) + "/" + item.entry.gameId + "_dl.zip";
    std::string expectedSha;
    std::string err;

    if (!net.downloadSave(config_, item.entry.gameId, zipPath, expectedSha, err)) {
        outLog = "Error descargando: " + err;
        return false;
    }

    std::string actualSha;
    if (!computeFileSha256(zipPath, actualSha, err)) {
        std::remove(zipPath.c_str());
        outLog = "Error SHA-256: " + err;
        return false;
    }

    if (!expectedSha.empty() && actualSha != expectedSha) {
        std::remove(zipPath.c_str());
        outLog = "SHA-256 invalido tras descarga! Abortado.";
        return false;
    }

    std::string backupPath;
    if (!createLocalBackup(item.entry.localPath, backupPath, err)) {
        std::remove(zipPath.c_str());
        outLog = "Error creando backup .bak: " + err;
        return false;
    }

    if (!extractZipToLocalSave(zipPath, item.entry.localPath, err)) {
        std::remove(zipPath.c_str());
        outLog = "Error extrayendo zip: " + err;
        return false;
    }

    std::remove(zipPath.c_str());
    refreshOne(index, net);
    outLog = item.entry.gameId + ": descargado.";
    if (!backupPath.empty()) {
        outLog += " Backup: " + backupPath;
    }
    item.lastActionMessage = outLog;
    return true;
}

}  // namespace savesync
