"""Runtime configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    """Application settings for the SaveSync backend."""

    api_key: str
    data_dir: Path
    max_upload_bytes: int = 128 * 1024 * 1024
    max_backups: int = 5

    @property
    def db_path(self) -> Path:
        return self.data_dir / "savesync.db"

    @property
    def saves_dir(self) -> Path:
        return self.data_dir / "saves"

    @property
    def backups_dir(self) -> Path:
        return self.data_dir / "backups"

    def ensure_directories(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.saves_dir.mkdir(parents=True, exist_ok=True)
        self.backups_dir.mkdir(parents=True, exist_ok=True)

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            api_key=os.getenv("SAVESYNC_API_KEY", "").strip(),
            data_dir=Path(os.getenv("SAVESYNC_DATA_DIR", "./data")),
            max_upload_bytes=int(
                os.getenv("SAVESYNC_MAX_UPLOAD_BYTES", str(128 * 1024 * 1024))
            ),
            max_backups=max(0, int(os.getenv("SAVESYNC_MAX_BACKUPS", "5"))),
        )
