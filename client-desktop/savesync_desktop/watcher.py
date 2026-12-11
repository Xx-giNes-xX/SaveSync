"""Watchdog file observer with per-game 3-second write debounce."""

from __future__ import annotations

import logging
import threading
from pathlib import Path

from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

from savesync_desktop.archive import IGNORED_DIR_NAMES
from savesync_desktop.config import GameMapping
from savesync_desktop.sync_service import SyncService

logger = logging.getLogger(__name__)


class DebouncedSaveHandler(FileSystemEventHandler):
    """Schedules a save upload after `debounce_seconds` of inactivity."""

    def __init__(self, sync_service: SyncService, debounce_seconds: float = 3.0) -> None:
        super().__init__()
        self._sync = sync_service
        self._debounce_seconds = debounce_seconds
        self._timers: dict[str, threading.Timer] = {}
        self._timer_lock = threading.Lock()

    def on_any_event(self, event: FileSystemEvent) -> None:
        if event.is_directory or event.event_type not in {"created", "modified", "moved"}:
            return

        candidate_paths = [Path(event.src_path)]
        dest_path = getattr(event, "dest_path", None)
        if dest_path:
            candidate_paths.append(Path(dest_path))

        for path in candidate_paths:
            if self._should_ignore(path):
                continue
            matched_game = self._match_game(path)
            if matched_game is not None:
                self._schedule_upload(matched_game)

    def _should_ignore(self, path: Path) -> bool:
        if path.name.endswith(".bak") or path.name.endswith(".bak.zip") or path.name.endswith(".tmp"):
            return True
        return any(part in IGNORED_DIR_NAMES for part in path.parts)

    def _match_game(self, changed_path: Path) -> GameMapping | None:
        resolved = changed_path.resolve()
        for game in self._sync.config.games:
            target = game.local_path.resolve()
            if resolved == target or resolved.is_relative_to(target):
                return game
        return None

    def _schedule_upload(self, game: GameMapping) -> None:
        if self._sync.is_suppressed(game.game_id):
            return

        with self._timer_lock:
            existing = self._timers.pop(game.game_id, None)
            if existing is not None:
                existing.cancel()

            timer = threading.Timer(
                self._debounce_seconds,
                self._run_upload,
                args=(game,),
            )
            timer.daemon = True
            self._timers[game.game_id] = timer
            timer.start()

    def _run_upload(self, game: GameMapping) -> None:
        try:
            uploaded = self._sync.upload_if_changed(game)
            if uploaded:
                logger.info("Auto-synced changes for %s", game.game_id)
        except Exception:
            logger.exception("Auto-upload failed for %s", game.game_id)

    def cancel_all(self) -> None:
        with self._timer_lock:
            for timer in self._timers.values():
                timer.cancel()
            self._timers.clear()


def start_watcher(sync_service: SyncService) -> tuple[Observer, DebouncedSaveHandler]:
    """Start watchdog Observer covering all configured game save paths."""
    handler = DebouncedSaveHandler(
        sync_service=sync_service,
        debounce_seconds=sync_service.config.debounce_seconds,
    )
    observer = Observer()

    watched_dirs: set[Path] = set()
    for game in sync_service.config.games:
        target = game.local_path
        watch_dir = target if target.is_dir() else target.parent
        watch_dir.mkdir(parents=True, exist_ok=True)
        resolved = watch_dir.resolve()
        if resolved not in watched_dirs:
            watched_dirs.add(resolved)
            observer.schedule(handler, str(resolved), recursive=True)
            logger.info("Watching %s (recursive)", resolved)

    observer.start()
    return observer, handler
