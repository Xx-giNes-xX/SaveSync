"""Synchronization orchestration for startup checks and file-change uploads."""

from __future__ import annotations

import logging
import threading
import time

from savesync_desktop.api_client import SaveSyncApiClient
from savesync_desktop.archive import (
    build_deterministic_zip,
    compute_content_sha256,
    create_local_backup,
    extract_zip_safely,
    get_latest_utc_timestamp,
)
from savesync_desktop.config import DesktopConfig, GameMapping, LocalStateStore

logger = logging.getLogger(__name__)


class SyncService:
    """Coordinates safe upload and download operations across configured games."""

    def __init__(
        self,
        config: DesktopConfig,
        api: SaveSyncApiClient,
        state: LocalStateStore,
    ) -> None:
        self.config = config
        self.api = api
        self.state = state
        self._lock = threading.Lock()
        self._suppressed_until: dict[str, float] = {}

    def is_suppressed(self, game_id: str) -> bool:
        return time.monotonic() < self._suppressed_until.get(game_id, 0.0)

    def sync_on_startup(self) -> dict[str, str]:
        """Check every configured game against the cloud and pull newer saves safely."""
        results: dict[str, str] = {}
        for game in self.config.games:
            try:
                results[game.game_id] = self.sync_game(game, allow_upload=True)
            except Exception as exc:
                logger.exception("Startup sync failed for %s", game.game_id)
                results[game.game_id] = f"ERROR: {exc}"
        return results

    def sync_game(self, game: GameMapping, allow_upload: bool = True) -> str:
        with self._lock:
            local_exists = game.local_path.exists()
            local_zip_hash: str | None = None
            local_ts: str | None = None

            if local_exists:
                try:
                    _, local_zip_hash, _ = build_deterministic_zip(game.local_path)
                    local_ts = get_latest_utc_timestamp(game.local_path)
                except FileNotFoundError:
                    local_exists = False

            status_info = self.api.get_status(
                game.game_id,
                local_hash=local_zip_hash,
                local_timestamp=local_ts,
            )
            sync_state = status_info["sync_state"]

            if sync_state == "IN_SYNC":
                return "IN_SYNC"

            if sync_state == "DOWNLOAD_AVAILABLE":
                self._download_and_apply(game)
                return "DOWNLOADED"

            if sync_state in {"UPLOAD_RECOMMENDED", "NOT_ON_SERVER"}:
                if local_exists and allow_upload:
                    uploaded = self._upload_if_changed(game, force=True)
                    return "UPLOADED" if uploaded else "UNCHANGED"
                return sync_state

            return sync_state

    def upload_if_changed(self, game: GameMapping) -> bool:
        with self._lock:
            return self._upload_if_changed(game, force=False)

    def _upload_if_changed(self, game: GameMapping, force: bool = False) -> bool:
        if not game.local_path.exists():
            return False

        try:
            zip_bytes, zip_sha256, content_sha256 = build_deterministic_zip(game.local_path)
        except FileNotFoundError:
            return False

        last_zip_hash = self.state.get_last_hash(game.game_id)
        last_content_hash = self.state.get_last_content_hash(game.game_id)
        if not force and last_zip_hash == zip_sha256 and last_content_hash == content_sha256:
            logger.debug("Skipping upload for %s: hash unchanged (%s)", game.game_id, zip_sha256[:8])
            return False

        local_ts = get_latest_utc_timestamp(game.local_path)
        meta = self.api.upload_save(
            game=game,
            zip_bytes=zip_bytes,
            zip_sha256=zip_sha256,
            local_timestamp=local_ts,
        )
        self.state.record_sync(
            game_id=game.game_id,
            zip_sha256=meta["sha256_hash"],
            content_sha256=content_sha256,
            timestamp=meta["timestamp"],
        )
        logger.info("Uploaded %s (%s)", game.game_id, meta["sha256_hash"][:8])
        return True

    def _download_and_apply(self, game: GameMapping) -> None:
        raw_zip, server_sha, server_ts = self.api.download_save(game.game_id)

        # Suppress watcher events triggered by our own extraction
        self._suppressed_until[game.game_id] = time.monotonic() + self.config.debounce_seconds + 2.0

        backup_path = create_local_backup(game.local_path)
        if backup_path:
            logger.info("Created local backup before overwrite: %s", backup_path)

        extract_zip_safely(raw_zip, game.local_path)

        content_hash = compute_content_sha256(game.local_path) or ""
        effective_zip_hash = server_sha or ""
        self.state.record_sync(
            game_id=game.game_id,
            zip_sha256=effective_zip_hash,
            content_sha256=content_hash,
            timestamp=server_ts or "",
        )
        logger.info("Downloaded & extracted %s", game.game_id)
