#include <3ds.h>
#include <malloc.h>

#include <cstdio>
#include <string>

#include "config.hpp"
#include "network.hpp"
#include "sync_manager.hpp"

namespace {

constexpr u32 kSocAlign = 0x1000;
constexpr u32 kSocBuffSize = 0x100000;

void renderUi(
    PrintConsole& top,
    PrintConsole& bottom,
    const savesync::SyncManager& manager,
    size_t selected,
    const std::string& statusLog) {
    consoleSelect(&top);
    consoleClear();
    std::printf("\x1b[36m=== SaveSync 3DS v1.0 ===\x1b[0m\n");
    std::printf("Juegos configurados:\n\n");

    const auto& items = manager.items();
    for (size_t i = 0; i < items.size(); ++i) {
        const auto& item = items[i];
        const char* marker = (i == selected) ? ">" : " ";
        const char* state = savesync::SyncManager::stateLabel(item.cloudStatus.state);

        const char* color = "\x1b[37m";
        switch (item.cloudStatus.state) {
            case savesync::CloudSyncState::InSync: color = "\x1b[32m"; break;
            case savesync::CloudSyncState::DownloadAvailable: color = "\x1b[33m"; break;
            case savesync::CloudSyncState::UploadRecommended: color = "\x1b[36m"; break;
            case savesync::CloudSyncState::Conflict:
            case savesync::CloudSyncState::Error: color = "\x1b[31m"; break;
            default: break;
        }

        std::printf(
            "%s %-24.24s [%s] %s%-12s\x1b[0m\n",
            marker,
            item.entry.name.c_str(),
            item.entry.platform.c_str(),
            color,
            state);
    }

    consoleSelect(&bottom);
    consoleClear();
    std::printf("\x1b[36mControles:\x1b[0m\n");
    std::printf(" [UP/DOWN] Seleccionar juego\n");
    std::printf(" [A] Sincronizar  [X] Subir forzado\n");
    std::printf(" [Y] Bajar (+ .bak) [R] Refrescar\n");
    std::printf(" [START] Salir\n\n");

    if (selected < items.size()) {
        const auto& cur = items[selected];
        std::printf("ID: %s\n", cur.entry.gameId.c_str());
        std::printf("Ruta: %.36s\n", cur.entry.localPath.c_str());
        std::printf(
            "Local: %s\n",
            cur.localTimestamp.empty() ? "(sin archivo)" : cur.localTimestamp.c_str());
        std::printf(
            "Nube : %s\n",
            cur.cloudStatus.serverTimestamp.empty()
                ? "(no en servidor)"
                : cur.cloudStatus.serverTimestamp.c_str());
        if (!cur.cloudStatus.errorMessage.empty()) {
            std::printf("\x1b[31mErr: %s\x1b[0m\n", cur.cloudStatus.errorMessage.c_str());
        }
    }

    std::printf("\n\x1b[33mLog:\x1b[0m %s\n", statusLog.c_str());
}

}  // namespace

int main(int argc, char* argv[]) {
    (void)argc;
    (void)argv;

    gfxInitDefault();
    PrintConsole topScreen;
    PrintConsole bottomScreen;
    consoleInit(GFX_TOP, &topScreen);
    consoleInit(GFX_BOTTOM, &bottomScreen);

    u32* socBuffer = static_cast<u32*>(memalign(kSocAlign, kSocBuffSize));
    Result socRes = socBuffer ? socInit(socBuffer, kSocBuffSize) : -1;

    savesync::AppConfig config;
    std::string configErr;
    bool configOk = savesync::loadConfig(savesync::kConfigPath, config, configErr);

    if (R_FAILED(socRes) || !configOk) {
        consoleSelect(&topScreen);
        std::printf("\x1b[31mError de inicializacion:\x1b[0m\n\n");
        if (R_FAILED(socRes)) {
            std::printf("- Fallo socInit (0x%08lX)\n", socRes);
        }
        if (!configOk) {
            std::printf("- Config: %s\n", configErr.c_str());
            std::printf("  Esperado en: %s\n", savesync::kConfigPath);
        }
        std::printf("\nPulsa START para salir.");

        while (aptMainLoop()) {
            hidScanInput();
            if (hidKeysDown() & KEY_START) break;
            gfxFlushBuffers();
            gfxSwapBuffers();
            gspWaitForVBlank();
        }

        if (R_SUCCEEDED(socRes)) socExit();
        free(socBuffer);
        gfxExit();
        return 0;
    }

    savesync::NetworkClient net;
    savesync::SyncManager manager(config);
    size_t selected = 0;
    std::string statusLog = "Consultando estado en la nube...";

    renderUi(topScreen, bottomScreen, manager, selected, statusLog);
    gfxFlushBuffers();
    gfxSwapBuffers();
    gspWaitForVBlank();

    manager.refreshAll(net);
    statusLog = "Listo.";
    renderUi(topScreen, bottomScreen, manager, selected, statusLog);

    while (aptMainLoop()) {
        hidScanInput();
        u32 kDown = hidKeysDown();

        if (kDown & KEY_START) break;

        bool dirty = false;
        if ((kDown & KEY_DOWN) && selected + 1 < manager.items().size()) {
            ++selected;
            dirty = true;
        } else if ((kDown & KEY_UP) && selected > 0) {
            --selected;
            dirty = true;
        } else if (kDown & KEY_R) {
            statusLog = "Actualizando estados...";
            renderUi(topScreen, bottomScreen, manager, selected, statusLog);
            gfxFlushBuffers();
            gfxSwapBuffers();
            manager.refreshAll(net);
            statusLog = "Estados actualizados.";
            dirty = true;
        } else if (kDown & KEY_A) {
            statusLog = "Sincronizando...";
            renderUi(topScreen, bottomScreen, manager, selected, statusLog);
            gfxFlushBuffers();
            gfxSwapBuffers();
            manager.smartSync(selected, net, statusLog);
            dirty = true;
        } else if (kDown & KEY_X) {
            statusLog = "Subiendo partida...";
            renderUi(topScreen, bottomScreen, manager, selected, statusLog);
            gfxFlushBuffers();
            gfxSwapBuffers();
            manager.forceUpload(selected, net, statusLog);
            dirty = true;
        } else if (kDown & KEY_Y) {
            statusLog = "Descargando partida (+ .bak)...";
            renderUi(topScreen, bottomScreen, manager, selected, statusLog);
            gfxFlushBuffers();
            gfxSwapBuffers();
            manager.forceDownload(selected, net, statusLog);
            dirty = true;
        }

        if (dirty) {
            renderUi(topScreen, bottomScreen, manager, selected, statusLog);
        }

        gfxFlushBuffers();
        gfxSwapBuffers();
        gspWaitForVBlank();
    }

    socExit();
    free(socBuffer);
    gfxExit();
    return 0;
}
