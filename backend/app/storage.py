"""Archive validation, SHA-256 verification, Zip-Slip protection, and .bak rotation."""

from __future__ import annotations

import hashlib
import hmac
import io
import os
import re
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from fastapi import HTTPException, status

from app.config import Settings

GAME_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
PLATFORM_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,32}$")


def validate_game_id(game_id: str) -> str:
    if not GAME_ID_PATTERN.fullmatch(game_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid game_id. Allowed characters: A-Z, a-z, 0-9, '_', '-' (1-64 chars).",
        )
    return game_id


def validate_platform(platform: str) -> str:
    cleaned = platform.strip().lower()
    if not PLATFORM_PATTERN.fullmatch(cleaned):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid platform identifier.",
        )
    return cleaned


def parse_utc_timestamp(raw_timestamp: str) -> datetime:
    """Parse an ISO-8601 timestamp string and normalize to UTC."""
    normalized = raw_timestamp.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid ISO-8601 timestamp: '{raw_timestamp}'.",
        ) from exc

    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def format_utc_timestamp(dt: datetime) -> str:
    """Format a datetime as UTC ISO-8601 with trailing 'Z'."""
    utc_dt = dt.astimezone(timezone.utc).replace(microsecond=0)
    return utc_dt.isoformat().replace("+00:00", "Z")


def _assert_safe_zip_member(member_name: str) -> None:
    if "\x00" in member_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Zip archive contains invalid null byte in entry name.",
        )

    normalized = member_name.replace("\\", "/")
    if normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsafe absolute path in zip archive: '{member_name}'.",
        )

    parts = PurePosixPath(normalized).parts
    if ".." in parts:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Path traversal detected in zip archive: '{member_name}'.",
        )


def validate_and_hash_zip(
    raw_bytes: bytes,
    max_upload_bytes: int,
    expected_sha256: str | None = None,
) -> str:
    """Validate zip structure, Zip-Slip safety, and optional SHA-256 digest."""
    if not raw_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )

    if len(raw_bytes) > max_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Uploaded archive exceeds limit of {max_upload_bytes} bytes.",
        )

    computed_sha256 = hashlib.sha256(raw_bytes).hexdigest().lower()

    if expected_sha256 is not None and expected_sha256.strip():
        cleaned_expected = expected_sha256.strip().lower()
        if not hmac.compare_digest(computed_sha256, cleaned_expected):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"SHA-256 mismatch: expected '{cleaned_expected}', "
                    f"computed '{computed_sha256}'."
                ),
            )

    try:
        with zipfile.ZipFile(io.BytesIO(raw_bytes), mode="r") as zf:
            corrupted_member = zf.testzip()
            if corrupted_member is not None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Corrupted zip entry: '{corrupted_member}'.",
                )

            infos = zf.infolist()
            if not infos:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Uploaded zip archive contains no entries.",
                )

            for info in infos:
                _assert_safe_zip_member(info.filename)
    except zipfile.BadZipFile as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is not a valid .zip archive.",
        ) from exc

    return computed_sha256


def get_archive_path(settings: Settings, game_id: str) -> Path:
    return settings.saves_dir / f"{game_id}.zip"


def save_archive_with_backup(
    settings: Settings,
    game_id: str,
    raw_bytes: bytes,
) -> Path:
    """Rotate existing server archive to a .bak.zip file, then atomically write the new .zip."""
    settings.ensure_directories()
    target_path = get_archive_path(settings, game_id)

    if target_path.exists() and settings.max_backups > 0:
        game_backup_dir = settings.backups_dir / game_id
        game_backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
        backup_path = game_backup_dir / f"{game_id}_{stamp}.bak.zip"
        shutil.copy2(target_path, backup_path)

        backups = sorted(
            game_backup_dir.glob(f"{game_id}_*.bak.zip"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        for obsolete in backups[settings.max_backups :]:
            obsolete.unlink(missing_ok=True)

    temp_path = settings.saves_dir / f".{game_id}.{os.getpid()}.tmp.zip"
    temp_path.write_bytes(raw_bytes)
    os.replace(temp_path, target_path)
    return target_path
