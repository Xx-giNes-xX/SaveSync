#include "network.hpp"

#include <curl/curl.h>

#include <algorithm>
#include <cctype>
#include <cstdio>
#include <cstring>

#include "json_min.hpp"
#include "zip_utils.hpp"

namespace savesync {

namespace {

size_t writeToString(void* ptr, size_t size, size_t nmemb, void* userdata) {
    auto* out = static_cast<std::string*>(userdata);
    out->append(static_cast<const char*>(ptr), size * nmemb);
    return size * nmemb;
}

size_t writeToFile(void* ptr, size_t size, size_t nmemb, void* userdata) {
    FILE* f = static_cast<FILE*>(userdata);
    return std::fwrite(ptr, size, nmemb, f);
}

struct HeaderCapture {
    std::string sha256;
};

size_t captureHeader(char* buffer, size_t size, size_t nitems, void* userdata) {
    size_t total = size * nitems;
    std::string line(buffer, total);
    auto* cap = static_cast<HeaderCapture*>(userdata);

    std::string lower = line;
    std::transform(lower.begin(), lower.end(), lower.begin(), [](unsigned char c) {
        return static_cast<char>(std::tolower(c));
    });

    const std::string prefix = "x-save-sha256:";
    if (lower.compare(0, prefix.size(), prefix) == 0) {
        std::string val = line.substr(prefix.size());
        while (!val.empty() && (val.front() == ' ' || val.front() == '\t')) val.erase(val.begin());
        while (!val.empty() && (val.back() == '\r' || val.back() == '\n' || val.back() == ' ')) {
            val.pop_back();
        }
        cap->sha256 = val;
    }
    return total;
}

void configureCommonCurl(CURL* curl, const AppConfig& config, struct curl_slist*& headers) {
    std::string apiHeader = "X-API-Key: " + config.apiKey;
    headers = curl_slist_append(headers, apiHeader.c_str());

    curl_easy_setopt(curl, CURLOPT_HTTPHEADER, headers);
    curl_easy_setopt(curl, CURLOPT_FOLLOWLOCATION, 1L);
    curl_easy_setopt(curl, CURLOPT_TIMEOUT, 30L);
    curl_easy_setopt(curl, CURLOPT_CONNECTTIMEOUT, 10L);
    curl_easy_setopt(curl, CURLOPT_USERAGENT, "SaveSync-3DS/1.0");

    if (config.verifyTls) {
        curl_easy_setopt(curl, CURLOPT_SSL_VERIFYPEER, 1L);
        curl_easy_setopt(curl, CURLOPT_SSL_VERIFYHOST, 2L);
        if (!config.caCertPath.empty() && pathExists(config.caCertPath)) {
            curl_easy_setopt(curl, CURLOPT_CAINFO, config.caCertPath.c_str());
        }
    } else {
        curl_easy_setopt(curl, CURLOPT_SSL_VERIFYPEER, 0L);
        curl_easy_setopt(curl, CURLOPT_SSL_VERIFYHOST, 0L);
    }
}

CloudSyncState parseSyncState(const std::string& raw) {
    if (raw == "IN_SYNC") return CloudSyncState::InSync;
    if (raw == "DOWNLOAD_AVAILABLE") return CloudSyncState::DownloadAvailable;
    if (raw == "UPLOAD_RECOMMENDED") return CloudSyncState::UploadRecommended;
    if (raw == "NOT_ON_SERVER") return CloudSyncState::NotOnServer;
    if (raw == "CONFLICT") return CloudSyncState::Conflict;
    return CloudSyncState::Unknown;
}

}  // namespace

NetworkClient::NetworkClient() {
    curl_global_init(CURL_GLOBAL_DEFAULT);
}

NetworkClient::~NetworkClient() {
    curl_global_cleanup();
}

CloudStatusResult NetworkClient::fetchStatus(
    const AppConfig& config,
    const std::string& gameId,
    const std::string& localHash,
    const std::string& localTimestamp) {
    CloudStatusResult res;
    CURL* curl = curl_easy_init();
    if (!curl) {
        res.state = CloudSyncState::Error;
        res.errorMessage = "curl_easy_init failed";
        return res;
    }

    std::string url = config.serverUrl + "/api/v1/saves/" + gameId + "/status";
    std::string sep = "?";
    if (!localHash.empty()) {
        char* esc = curl_easy_escape(curl, localHash.c_str(), static_cast<int>(localHash.size()));
        url += sep + "local_hash=" + std::string(esc);
        curl_free(esc);
        sep = "&";
    }
    if (!localTimestamp.empty()) {
        char* esc = curl_easy_escape(curl, localTimestamp.c_str(), static_cast<int>(localTimestamp.size()));
        url += sep + "local_timestamp=" + std::string(esc);
        curl_free(esc);
    }

    std::string body;
    struct curl_slist* headers = nullptr;
    configureCommonCurl(curl, config, headers);
    curl_easy_setopt(curl, CURLOPT_URL, url.c_str());
    curl_easy_setopt(curl, CURLOPT_WRITEFUNCTION, writeToString);
    curl_easy_setopt(curl, CURLOPT_WRITEDATA, &body);

    CURLcode rc = curl_easy_perform(curl);
    long httpCode = 0;
    curl_easy_getinfo(curl, CURLINFO_RESPONSE_CODE, &httpCode);
    curl_slist_free_all(headers);
    curl_easy_cleanup(curl);

    if (rc != CURLE_OK) {
        res.state = CloudSyncState::Error;
        res.errorMessage = std::string("Network error: ") + curl_easy_strerror(rc);
        return res;
    }
    if (httpCode < 200 || httpCode >= 300) {
        res.state = CloudSyncState::Error;
        res.errorMessage = "HTTP " + std::to_string(httpCode);
        return res;
    }

    JsonValue json;
    std::string parseErr;
    if (!parseJson(body, json, parseErr) || !json.isObject()) {
        res.state = CloudSyncState::Error;
        res.errorMessage = "Invalid status JSON: " + parseErr;
        return res;
    }

    res.existsOnServer = json.getBool("exists_on_server", false);
    res.cloudNewer = json.getBool("cloud_newer", false);
    res.state = parseSyncState(json.getString("sync_state"));

    if (const JsonValue* meta = json.get("server_metadata"); meta && meta->isObject()) {
        res.serverTimestamp = meta->getString("timestamp");
        res.serverSha256 = meta->getString("sha256_hash");
        res.serverDevice = meta->getString("device_origin");
    }

    return res;
}

bool NetworkClient::uploadSave(
    const AppConfig& config,
    const GameEntry& game,
    const std::string& zipPath,
    const std::string& sha256Hex,
    const std::string& localTimestamp,
    std::string& outError) {
    CURL* curl = curl_easy_init();
    if (!curl) {
        outError = "curl_easy_init failed";
        return false;
    }

    std::string url = config.serverUrl + "/api/v1/saves/" + game.gameId;

    curl_mime* mime = curl_mime_init(curl);
    curl_mimepart* part = curl_mime_addpart(mime);
    curl_mime_name(part, "file");
    curl_mime_filedata(part, zipPath.c_str());

    part = curl_mime_addpart(mime);
    curl_mime_name(part, "platform");
    curl_mime_data(part, game.platform.c_str(), CURL_ZERO_TERMINATED);

    part = curl_mime_addpart(mime);
    curl_mime_name(part, "device_origin");
    curl_mime_data(part, config.deviceId.c_str(), CURL_ZERO_TERMINATED);

    if (!localTimestamp.empty()) {
        part = curl_mime_addpart(mime);
        curl_mime_name(part, "timestamp");
        curl_mime_data(part, localTimestamp.c_str(), CURL_ZERO_TERMINATED);
    }

    if (!sha256Hex.empty()) {
        part = curl_mime_addpart(mime);
        curl_mime_name(part, "sha256_hash");
        curl_mime_data(part, sha256Hex.c_str(), CURL_ZERO_TERMINATED);
    }

    std::string body;
    struct curl_slist* headers = nullptr;
    configureCommonCurl(curl, config, headers);
    curl_easy_setopt(curl, CURLOPT_URL, url.c_str());
    curl_easy_setopt(curl, CURLOPT_MIMEPOST, mime);
    curl_easy_setopt(curl, CURLOPT_WRITEFUNCTION, writeToString);
    curl_easy_setopt(curl, CURLOPT_WRITEDATA, &body);

    CURLcode rc = curl_easy_perform(curl);
    long httpCode = 0;
    curl_easy_getinfo(curl, CURLINFO_RESPONSE_CODE, &httpCode);

    curl_mime_free(mime);
    curl_slist_free_all(headers);
    curl_easy_cleanup(curl);

    if (rc != CURLE_OK) {
        outError = std::string("Upload failed: ") + curl_easy_strerror(rc);
        return false;
    }
    if (httpCode < 200 || httpCode >= 300) {
        outError = "Upload HTTP " + std::to_string(httpCode) + ": " + body;
        return false;
    }

    return true;
}

bool NetworkClient::downloadSave(
    const AppConfig& config,
    const std::string& gameId,
    const std::string& outZipPath,
    std::string& outExpectedSha256,
    std::string& outError) {
    CURL* curl = curl_easy_init();
    if (!curl) {
        outError = "curl_easy_init failed";
        return false;
    }

    FILE* f = std::fopen(outZipPath.c_str(), "wb");
    if (!f) {
        curl_easy_cleanup(curl);
        outError = "Cannot open temp zip for download: " + outZipPath;
        return false;
    }

    std::string url = config.serverUrl + "/api/v1/saves/" + gameId;
    HeaderCapture cap;
    struct curl_slist* headers = nullptr;
    configureCommonCurl(curl, config, headers);
    curl_easy_setopt(curl, CURLOPT_URL, url.c_str());
    curl_easy_setopt(curl, CURLOPT_WRITEFUNCTION, writeToFile);
    curl_easy_setopt(curl, CURLOPT_WRITEDATA, f);
    curl_easy_setopt(curl, CURLOPT_HEADERFUNCTION, captureHeader);
    curl_easy_setopt(curl, CURLOPT_HEADERDATA, &cap);

    CURLcode rc = curl_easy_perform(curl);
    long httpCode = 0;
    curl_easy_getinfo(curl, CURLINFO_RESPONSE_CODE, &httpCode);

    std::fclose(f);
    curl_slist_free_all(headers);
    curl_easy_cleanup(curl);

    if (rc != CURLE_OK) {
        std::remove(outZipPath.c_str());
        outError = std::string("Download failed: ") + curl_easy_strerror(rc);
        return false;
    }
    if (httpCode < 200 || httpCode >= 300) {
        std::remove(outZipPath.c_str());
        outError = "Download HTTP " + std::to_string(httpCode);
        return false;
    }

    outExpectedSha256 = cap.sha256;
    return true;
}

}  // namespace savesync
