"""Configuration and local sync state persistence."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class GameMapping:
    game_id: str
    name: str
    platform: str
    local_path: Path


@dataclass(frozen=True)
class DesktopConfig:
    server_url: str
    api_key: str
    device_id: str = "desktop-pc"
    debounce_seconds: float = 3.0
    verify_tls: bool = True
    games: list[GameMapping] = field(default_factory=list)

    @classmethod
    def load(cls, config_path: Path) -> "DesktopConfig":
        raw = json.loads(config_path.read_text(encoding="utf-8"))
        games = [
            GameMapping(
                game_id=item["game_id"].strip(),
                name=item.get("name", item["game_id"]).strip(),
                platform=item.get("platform", "retro").strip().lower(),
                local_path=Path(item["local_path"]).expanduser(),
            )
            for item in raw.get("games", [])
        ]
        return cls(
            server_url=raw["server_url"].rstrip("/"),
            api_key=raw["api_key"].strip(),
            device_id=raw.get("device_id", "desktop-pc").strip(),
            debounce_seconds=float(raw.get("debounce_seconds", 3.0)),
            verify_tls=bool(raw.get("verify_tls", True)),
            games=games,
        )


class LocalStateStore:
    """Tracks the last uploaded/downloaded content hash per game_id."""

    def __init__(self, state_path: Path) -> None:
        self._path = state_path
        self._data: dict[str, dict[str, str]] = {}
        if self._path.exists():
            try:
                self._data = json.loads(self._path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                self._data = {}

    def get_last_hash(self, game_id: str) -> str | None:
        return self._data.get(game_id, {}).get("zip_sha256")

    def get_last_content_hash(self, game_id: str) -> str | None:
        return self._data.get(game_id, {}).get("content_sha256")

    def record_sync(
        self,
        game_id: str,
        zip_sha256: str,
        content_sha256: str,
        timestamp: str,
    ) -> None:
        self._data[game_id] = {
            "zip_sha256": zip_sha256,
            "content_sha256": content_sha256,
            "timestamp": timestamp,
        }
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(self._data, indent=2), encoding="utf-8")
