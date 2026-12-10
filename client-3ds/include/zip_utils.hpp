#pragma once

#include <string>

namespace savesync {

bool pathExists(const std::string& path);
bool isDirectory(const std::string& path);
bool ensureDirectoryRecursive(const std::string& dirPath);

// Computes lowercase hex SHA-256 of a file using mbedTLS.
bool computeFileSha256(const std::string& filePath, std::string& outHex, std::string& outError);

// Computes the newest UTC modification timestamp in ISO-8601 (YYYY-MM-DDTHH:MM:SSZ).
std::string getLatestUtcTimestamp(const std::string& localPath);

// Packages a file or directory (skipping backups/ and *.bak) into a .zip archive.
bool zipLocalSave(const std::string& localPath, const std::string& outZipPath, std::string& outError);

// Creates a local .bak backup before any overwrite occurs.
bool createLocalBackup(const std::string& localPath, std::string& outBackupPath, std::string& outError);

// Safely extracts a .zip archive (with Zip-Slip path traversal checks) into localPath.
bool extractZipToLocalSave(const std::string& zipPath, const std::string& localPath, std::string& outError);

}  // namespace savesync
