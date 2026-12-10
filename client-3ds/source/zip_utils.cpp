#include "zip_utils.hpp"

#include <dirent.h>
#include <mbedtls/sha256.h>
#include <minizip/unzip.h>
#include <minizip/zip.h>
#include <sys/stat.h>

#include <algorithm>
#include <cerrno>
#include <cstdio>
#include <cstring>
#include <ctime>
#include <vector>

namespace savesync {

namespace {

bool endsWith(const std::string& str, const std::string& suffix) {
    return str.size() >= suffix.size() &&
           str.compare(str.size() - suffix.size(), suffix.size(), suffix) == 0;
}

std::string joinPath(const std::string& a, const std::string& b) {
    if (a.empty()) return b;
    if (a.back() == '/') return a + b;
    return a + "/" + b;
}

std::string parentDir(const std::string& path) {
    size_t pos = path.find_last_of('/');
    if (pos == std::string::npos) return "";
    return path.substr(0, pos);
}

std::string baseName(const std::string& path) {
    size_t pos = path.find_last_of('/');
    if (pos == std::string::npos) return path;
    return path.substr(pos + 1);
}

bool isSafeZipEntry(const std::string& name) {
    if (name.empty() || name[0] == '/' || name[0] == '\\') return false;
    if (name.find("..") != std::string::npos) return false;
    if (name.find(':') != std::string::npos) return false;
    return true;
}

bool copyFile(const std::string& src, const std::string& dst, std::string& outError) {
    FILE* in = std::fopen(src.c_str(), "rb");
    if (!in) {
        outError = "Failed to open source file for copy: " + src;
        return false;
    }
    ensureDirectoryRecursive(parentDir(dst));
    FILE* out = std::fopen(dst.c_str(), "wb");
    if (!out) {
        std::fclose(in);
        outError = "Failed to create destination file: " + dst;
        return false;
    }

    char buf[16384];
    size_t n = 0;
    while ((n = std::fread(buf, 1, sizeof(buf), in)) > 0) {
        if (std::fwrite(buf, 1, n, out) != n) {
            std::fclose(in);
            std::fclose(out);
            outError = "Write error while copying to " + dst;
            return false;
        }
    }
    std::fclose(in);
    std::fclose(out);
    return true;
}

void collectFilesRecursive(
    const std::string& rootDir,
    const std::string& relPrefix,
    std::vector<std::pair<std::string, std::string>>& outFiles) {
    DIR* dir = opendir(rootDir.c_str());
    if (!dir) return;

    struct dirent* ent = nullptr;
    while ((ent = readdir(dir)) != nullptr) {
        std::string name = ent->d_name;
        if (name == "." || name == ".." || name == "backups") continue;
        if (endsWith(name, ".bak")) continue;

        std::string full = joinPath(rootDir, name);
        std::string rel = relPrefix.empty() ? name : joinPath(relPrefix, name);
        if (isDirectory(full)) {
            collectFilesRecursive(full, rel, outFiles);
        } else {
            outFiles.emplace_back(full, rel);
        }
    }
    closedir(dir);
}

bool copyDirRecursive(const std::string& srcDir, const std::string& dstDir, std::string& outError) {
    std::vector<std::pair<std::string, std::string>> files;
    collectFilesRecursive(srcDir, "", files);
    ensureDirectoryRecursive(dstDir);
    for (const auto& kv : files) {
        if (!copyFile(kv.first, joinPath(dstDir, kv.second), outError)) {
            return false;
        }
    }
    return true;
}

time_t newestMtimeRecursive(const std::string& path) {
    struct stat st {};
    if (stat(path.c_str(), &st) != 0) return 0;
    if (!S_ISDIR(st.st_mode)) return st.st_mtime;

    std::vector<std::pair<std::string, std::string>> files;
    collectFilesRecursive(path, "", files);
    time_t latest = st.st_mtime;
    for (const auto& kv : files) {
        struct stat fst {};
        if (stat(kv.first.c_str(), &fst) == 0 && fst.st_mtime > latest) {
            latest = fst.st_mtime;
        }
    }
    return latest;
}

}  // namespace

bool pathExists(const std::string& path) {
    struct stat st {};
    return stat(path.c_str(), &st) == 0;
}

bool isDirectory(const std::string& path) {
    struct stat st {};
    if (stat(path.c_str(), &st) != 0) return false;
    return S_ISDIR(st.st_mode);
}

bool ensureDirectoryRecursive(const std::string& dirPath) {
    if (dirPath.empty()) return true;
    std::string current;
    size_t start = 0;

    // Preserve sdmc:/ prefix
    size_t colon = dirPath.find(":/");
    if (colon != std::string::npos) {
        current = dirPath.substr(0, colon + 2);
        start = colon + 2;
    }

    while (start <= dirPath.size()) {
        size_t slash = dirPath.find('/', start);
        std::string segment = (slash == std::string::npos)
                                  ? dirPath.substr(start)
                                  : dirPath.substr(start, slash - start);
        if (!segment.empty()) {
            if (!current.empty() && current.back() != '/') current.push_back('/');
            current += segment;
            if (!pathExists(current)) {
                if (mkdir(current.c_str(), 0777) != 0 && errno != EEXIST) {
                    return false;
                }
            }
        }
        if (slash == std::string::npos) break;
        start = slash + 1;
    }
    return true;
}

bool computeFileSha256(const std::string& filePath, std::string& outHex, std::string& outError) {
    FILE* f = std::fopen(filePath.c_str(), "rb");
    if (!f) {
        outError = "Cannot open file for SHA-256: " + filePath;
        return false;
    }

    mbedtls_sha256_context ctx;
    mbedtls_sha256_init(&ctx);
    mbedtls_sha256_starts(&ctx, 0);

    unsigned char buf[16384];
    size_t n = 0;
    while ((n = std::fread(buf, 1, sizeof(buf), f)) > 0) {
        mbedtls_sha256_update(&ctx, buf, n);
    }
    std::fclose(f);

    unsigned char hash[32];
    mbedtls_sha256_finish(&ctx, hash);
    mbedtls_sha256_free(&ctx);

    static const char kHex[] = "0123456789abcdef";
    outHex.clear();
    outHex.reserve(64);
    for (unsigned char b : hash) {
        outHex.push_back(kHex[(b >> 4) & 0xF]);
        outHex.push_back(kHex[b & 0xF]);
    }
    return true;
}

std::string getLatestUtcTimestamp(const std::string& localPath) {
    time_t ts = newestMtimeRecursive(localPath);
    if (ts <= 0) return "";
    struct tm utcTm {};
    gmtime_r(&ts, &utcTm);
    char buf[32];
    std::snprintf(
        buf,
        sizeof(buf),
        "%04d-%02d-%02dT%02d:%02d:%02dZ",
        utcTm.tm_year + 1900,
        utcTm.tm_mon + 1,
        utcTm.tm_mday,
        utcTm.tm_hour,
        utcTm.tm_min,
        utcTm.tm_sec);
    return std::string(buf);
}

bool zipLocalSave(const std::string& localPath, const std::string& outZipPath, std::string& outError) {
    if (!pathExists(localPath)) {
        outError = "Local save path does not exist: " + localPath;
        return false;
    }

    ensureDirectoryRecursive(parentDir(outZipPath));

    std::vector<std::pair<std::string, std::string>> files;
    if (isDirectory(localPath)) {
        collectFilesRecursive(localPath, "", files);
        std::sort(files.begin(), files.end(), [](const auto& a, const auto& b) {
            return a.second < b.second;
        });
    } else {
        files.emplace_back(localPath, baseName(localPath));
    }

    if (files.empty()) {
        outError = "No save files found inside: " + localPath;
        return false;
    }

    zipFile zf = zipOpen(outZipPath.c_str(), APPEND_STATUS_CREATE);
    if (!zf) {
        outError = "Failed to create zip file: " + outZipPath;
        return false;
    }

    char buf[16384];
    for (const auto& kv : files) {
        zip_fileinfo zi {};
        if (zipOpenNewFileInZip(
                zf,
                kv.second.c_str(),
                &zi,
                nullptr,
                0,
                nullptr,
                0,
                nullptr,
                Z_DEFLATED,
                Z_DEFAULT_COMPRESSION) != ZIP_OK) {
            zipClose(zf, nullptr);
            outError = "Failed adding entry to zip: " + kv.second;
            return false;
        }

        FILE* in = std::fopen(kv.first.c_str(), "rb");
        if (!in) {
            zipCloseFileInZip(zf);
            zipClose(zf, nullptr);
            outError = "Cannot read save file: " + kv.first;
            return false;
        }

        size_t n = 0;
        while ((n = std::fread(buf, 1, sizeof(buf), in)) > 0) {
            if (zipWriteInFileInZip(zf, buf, static_cast<unsigned>(n)) < 0) {
                std::fclose(in);
                zipCloseFileInZip(zf);
                zipClose(zf, nullptr);
                outError = "Zip write failure for: " + kv.second;
                return false;
            }
        }
        std::fclose(in);
        zipCloseFileInZip(zf);
    }

    zipClose(zf, nullptr);
    return true;
}

bool createLocalBackup(const std::string& localPath, std::string& outBackupPath, std::string& outError) {
    if (!pathExists(localPath)) {
        outBackupPath.clear();
        return true;
    }

    time_t now = std::time(nullptr);
    struct tm utcTm {};
    gmtime_r(&now, &utcTm);
    char stamp[32];
    std::snprintf(
        stamp,
        sizeof(stamp),
        "%04d%02d%02dT%02d%02d%02dZ",
        utcTm.tm_year + 1900,
        utcTm.tm_mon + 1,
        utcTm.tm_mday,
        utcTm.tm_hour,
        utcTm.tm_min,
        utcTm.tm_sec);

    if (isDirectory(localPath)) {
        outBackupPath = joinPath(joinPath(localPath, "backups"), std::string(stamp) + ".bak");
        return copyDirRecursive(localPath, outBackupPath, outError);
    }

    outBackupPath = localPath + "." + stamp + ".bak";
    return copyFile(localPath, outBackupPath, outError);
}

bool extractZipToLocalSave(const std::string& zipPath, const std::string& localPath, std::string& outError) {
    unzFile uf = unzOpen(zipPath.c_str());
    if (!uf) {
        outError = "Failed to open downloaded zip: " + zipPath;
        return false;
    }

    // Determine whether localPath targets a single .sav/.srm file or a directory.
    bool targetIsSingleFile = !isDirectory(localPath) && !endsWith(localPath, "/");
    if (targetIsSingleFile) {
        // If localPath doesn't exist yet, check if its name has an extension like .sav/.srm
        std::string name = baseName(localPath);
        if (name.find('.') == std::string::npos) {
            targetIsSingleFile = false;
        }
    }

    unz_global_info gi {};
    if (unzGetGlobalInfo(uf, &gi) != UNZ_OK) {
        unzClose(uf);
        outError = "Failed reading zip global info";
        return false;
    }

    int rc = unzGoToFirstFile(uf);
    char filename[512];
    char buf[16384];

    while (rc == UNZ_OK) {
        unz_file_info fi {};
        if (unzGetCurrentFileInfo(uf, &fi, filename, sizeof(filename), nullptr, 0, nullptr, 0) != UNZ_OK) {
            unzClose(uf);
            outError = "Failed reading zip entry metadata";
            return false;
        }

        std::string entryName(filename);
        if (!isSafeZipEntry(entryName)) {
            unzClose(uf);
            outError = "Rejected unsafe zip entry: " + entryName;
            return false;
        }

        if (entryName.back() == '/') {
            if (!targetIsSingleFile) {
                ensureDirectoryRecursive(joinPath(localPath, entryName));
            }
            rc = unzGoToNextFile(uf);
            continue;
        }

        std::string destPath =
            (targetIsSingleFile && gi.number_entry == 1)
                ? localPath
                : joinPath(localPath, entryName);

        ensureDirectoryRecursive(parentDir(destPath));

        if (unzOpenCurrentFile(uf) != UNZ_OK) {
            unzClose(uf);
            outError = "Failed opening zip entry: " + entryName;
            return false;
        }

        FILE* out = std::fopen(destPath.c_str(), "wb");
        if (!out) {
            unzCloseCurrentFile(uf);
            unzClose(uf);
            outError = "Cannot write extracted save file: " + destPath;
            return false;
        }

        int readLen = 0;
        while ((readLen = unzReadCurrentFile(uf, buf, sizeof(buf))) > 0) {
            if (std::fwrite(buf, 1, static_cast<size_t>(readLen), out) != static_cast<size_t>(readLen)) {
                std::fclose(out);
                unzCloseCurrentFile(uf);
                unzClose(uf);
                outError = "Disk write error extracting: " + destPath;
                return false;
            }
        }
        std::fclose(out);
        unzCloseCurrentFile(uf);

        if (readLen < 0) {
            unzClose(uf);
            outError = "Corrupted zip stream in entry: " + entryName;
            return false;
        }

        rc = unzGoToNextFile(uf);
    }

    unzClose(uf);
    return true;
}

}  // namespace savesync
