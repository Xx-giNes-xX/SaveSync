"""Unit tests for Desktop archive hashing, .bak backups, and sync logic."""

from __future__ import annotations

import hashlib
import time
from pathlib import Path

from savesync_desktop.archive import (
    build_deterministic_zip,
    create_local_backup,
    extract_zip_safely,
)
from savesync_desktop.config import DesktopConfig, GameMapping, LocalStateStore
from savesync_desktop.sync_service import SyncService
from savesync_desktop.watcher import DebouncedSaveHandler


class FakeApiClient:
    def __init__(self) -> None:
        self.cloud: dict[str, tuple[bytes, str, str]] = {}
        self.uploads: list[str] = []

    def get_status(
        self,
        game_id: str,
        local_hash: str | None = None,
        local_timestamp: str | None = None,
    ) -> dict:
        if game_id not in self.cloud:
            return {"game_id": game_id, "exists_on_server": False, "sync_state": "NOT_ON_SERVER"}
        _, server_sha, server_ts = self.cloud[game_id]
        if local_hash == server_sha:
            return {"game_id": game_id, "exists_on_server": True, "sync_state": "IN_SYNC"}
        if not local_timestamp or server_ts > local_timestamp:
            return {"game_id": game_id, "exists_on_server": True, "sync_state": "DOWNLOAD_AVAILABLE"}
        return {"game_id": game_id, "exists_on_server": True, "sync_state": "UPLOAD_RECOMMENDED"}

    def upload_save(
        self,
        game: GameMapping,
        zip_bytes: bytes,
        zip_sha256: str,
        local_timestamp: str | None,
    ) -> dict:
        self.uploads.append(game.game_id)
        ts = local_timestamp or "2026-12-10T12:00:00Z"
        self.cloud[game.game_id] = (zip_bytes, zip_sha256, ts)
        return {"game_id": game.game_id, "sha256_hash": zip_sha256, "timestamp": ts}

    def download_save(self, game_id: str) -> tuple[bytes, str | None, str | None]:
        return self.cloud[game_id]


def test_deterministic_zip_and_backup_before_overwrite(tmp_path: Path) -> None:
    save_file = tmp_path / "emerald.sav"
    save_file.write_bytes(b"OLD_SAVE_BYTES")

    zip1, sha1, _ = build_deterministic_zip(save_file)
    zip2, sha2, _ = build_deterministic_zip(save_file)
    assert zip1 == zip2
    assert sha1 == sha2

    backup = create_local_backup(save_file)
    assert backup is not None
    assert backup.exists()
    assert backup.name.endswith(".bak")
    assert backup.read_bytes() == b"OLD_SAVE_BYTES"

    new_save = tmp_path / "src" / "emerald.sav"
    new_save.parent.mkdir()
    new_save.write_bytes(b"NEW_CLOUD_SAVE")
    new_zip, _, _ = build_deterministic_zip(new_save)
    extract_zip_safely(new_zip, save_file)
    assert save_file.read_bytes() == b"NEW_CLOUD_SAVE"


def test_startup_download_creates_bak_and_skips_unchanged_upload(tmp_path: Path) -> None:
    local_save = tmp_path / "platinum.sav"
    local_save.write_bytes(b"OLDER_LOCAL")

    cloud_src = tmp_path / "cloud_src" / "platinum.sav"
    cloud_src.parent.mkdir()
    cloud_src.write_bytes(b"NEWER_CLOUD")
    cloud_zip, cloud_sha, _ = build_deterministic_zip(cloud_src)

    cfg = DesktopConfig(
        server_url="http://localhost:8000",
        api_key="test",
        debounce_seconds=0.1,
        games=[
            GameMapping(
                game_id="pokemon_platinum",
                name="Platinum",
                platform="nds",
                local_path=local_save,
            )
        ],
    )
    api = FakeApiClient()
    api.cloud["pokemon_platinum"] = (cloud_zip, cloud_sha, "2099-01-01T00:00:00Z")
    state = LocalStateStore(tmp_path / "state.json")
    service = SyncService(cfg, api, state)  # type: ignore[arg-type]

    results = service.sync_on_startup()
    assert results["pokemon_platinum"] == "DOWNLOADED"
    assert local_save.read_bytes() == b"NEWER_CLOUD"
    assert len(list(tmp_path.glob("platinum.sav.*.bak"))) == 1

    # Unchanged local file should not trigger a new upload
    assert service.upload_if_changed(cfg.games[0]) is False
    assert api.uploads == []


def test_debounce_waits_for_writes_to_settle(tmp_path: Path) -> None:
    local_save = tmp_path / "fusion.srm"
    local_save.write_bytes(b"SAVE_1")
    cfg = DesktopConfig(
        server_url="http://localhost:8000",
        api_key="test",
        debounce_seconds=0.15,
        games=[
            GameMapping(
                game_id="metroid_fusion",
                name="Metroid Fusion",
                platform="gba",
                local_path=local_save,
            )
        ],
    )
    api = FakeApiClient()
    state = LocalStateStore(tmp_path / "state.json")
    service = SyncService(cfg, api, state)  # type: ignore[arg-type]
    handler = DebouncedSaveHandler(service, debounce_seconds=0.15)

    class DummyEvent:
        is_directory = False
        event_type = "modified"
        src_path = str(local_save)

    handler.on_any_event(DummyEvent())  # type: ignore[arg-type]
    time.sleep(0.05)
    local_save.write_bytes(b"SAVE_2")
    handler.on_any_event(DummyEvent())  # type: ignore[arg-type]

    # Should not have uploaded yet
    assert api.uploads == []
    time.sleep(0.25)
    assert api.uploads == ["metroid_fusion"]
    expected_sha = hashlib.sha256(build_deterministic_zip(local_save)[0]).hexdigest()
    assert api.cloud["metroid_fusion"][1] == expected_sha
    handler.cancel_all()
