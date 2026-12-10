"""SQLite metadata persistence for SaveSync."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from app.models import SaveMetadata


class SaveDatabase:
    """Thin SQLite repository storing per-game savegame metadata."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def init_db(self) -> None:
        """Create the saves table and index if they do not exist."""
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS saves (
                    game_id TEXT PRIMARY KEY,
                    platform TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    sha256_hash TEXT NOT NULL,
                    device_origin TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_saves_updated_at ON saves(updated_at DESC);"
            )
            conn.commit()

    def list_saves(self) -> list[SaveMetadata]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT game_id, platform, timestamp, sha256_hash, device_origin, size_bytes, updated_at
                FROM saves
                ORDER BY game_id ASC;
                """
            ).fetchall()
        return [self._row_to_model(row) for row in rows]

    def get_save(self, game_id: str) -> SaveMetadata | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT game_id, platform, timestamp, sha256_hash, device_origin, size_bytes, updated_at
                FROM saves
                WHERE game_id = ?;
                """,
                (game_id,),
            ).fetchone()
        return self._row_to_model(row) if row is not None else None

    def upsert_save(self, metadata: SaveMetadata) -> SaveMetadata:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO saves (
                    game_id, platform, timestamp, sha256_hash, device_origin, size_bytes, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(game_id) DO UPDATE SET
                    platform = excluded.platform,
                    timestamp = excluded.timestamp,
                    sha256_hash = excluded.sha256_hash,
                    device_origin = excluded.device_origin,
                    size_bytes = excluded.size_bytes,
                    updated_at = excluded.updated_at;
                """,
                (
                    metadata.game_id,
                    metadata.platform,
                    metadata.timestamp,
                    metadata.sha256_hash,
                    metadata.device_origin,
                    metadata.size_bytes,
                    metadata.updated_at,
                ),
            )
            conn.commit()
        return metadata

    @staticmethod
    def _row_to_model(row: sqlite3.Row) -> SaveMetadata:
        return SaveMetadata(
            game_id=row["game_id"],
            platform=row["platform"],
            timestamp=row["timestamp"],
            sha256_hash=row["sha256_hash"],
            device_origin=row["device_origin"],
            size_bytes=row["size_bytes"],
            updated_at=row["updated_at"],
        )
