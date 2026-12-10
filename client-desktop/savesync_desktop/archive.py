"""Deterministic zip packaging, SHA-256 hashing, Zip-Slip protection, and .bak backups."""

from __future__ import annotations

import hashlib
import io
import re
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

IGNORED_DIR_NAMES = {".savesync_backups", "backups"}
FIXED_ZIP_DATE = (2020, 1, 1, 0, 0, 0)


def _is_ignored(path: Path) -> bool:
    if path.name.endswith(".bak") or path.name.endswith(".bak.zip"):
        return True
    return any(part in IGNORED_DIR_NAMES for part in path.parts)


def collect_save_files(local_path: Path) -> list[tuple[Path, str]]:
    """Return sorted (absolute_path, archive_relative_posix_path) pairs."""
    if not local_path.exists():
        return []
    if local_path.is_file():
        return [(local_path, local_path.name)]

    files: list[tuple[Path, str]] = []
    for item in local_path.rglob("*"):
        if item.is_file() and not _is_ignored(item.relative_to(local_path)):
            rel = item.relative_to(local_path).as_posix()
            files.append((item, rel))
    files.sort(key=lambda pair: pair[1])
    return files


def compute_content_sha256(local_path: Path) -> str | None:
    """Compute a deterministic SHA-256 over relative filenames and file contents."""
    files = collect_save_files(local_path)
    if not files:
        return None
    hasher = hashlib.sha256()
    for abs_path, rel_name in files:
        hasher.update(rel_name.encode("utf-8"))
        hasher.update(b"\x00")
        hasher.update(abs_path.read_bytes())
        hasher.update(b"\x00")
    return hasher.hexdigest()


def get_latest_utc_timestamp(local_path: Path) -> str | None:
    files = collect_save_files(local_path)
    if not files:
        return None
    newest_mtime = max(abs_path.stat().st_mtime for abs_path, _ in files)
    dt = datetime.fromtimestamp(newest_mtime, tz=timezone.utc).replace(microsecond=0)
    return dt.isoformat().replace("+00:00", "Z")


def build_deterministic_zip(local_path: Path) -> tuple[bytes, str, str]:
    """Create a deterministic in-memory .zip and return (zip_bytes, zip_sha256, content_sha256)."""
    files = collect_save_files(local_path)
    if not files:
        raise FileNotFoundError(f"No save files found at {local_path}")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for abs_path, rel_name in files:
            info = zipfile.ZipInfo(filename=rel_name, date_time=FIXED_ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, abs_path.read_bytes())

    zip_bytes = buf.getvalue()
    zip_sha256 = hashlib.sha256(zip_bytes).hexdigest()
    content_sha256 = compute_content_sha256(local_path) or ""
    return zip_bytes, zip_sha256, content_sha256


def create_local_backup(local_path: Path) -> Path | None:
    """Create a .bak backup before overwriting any local save file or directory."""
    if not local_path.exists():
        return None

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    if local_path.is_file():
        backup_path = local_path.with_name(f"{local_path.name}.{stamp}.bak")
        shutil.copy2(local_path, backup_path)
        return backup_path

    files = collect_save_files(local_path)
    if not files:
        return None
    backup_dir = local_path / ".savesync_backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup_zip = backup_dir / f"{stamp}.bak.zip"
    with zipfile.ZipFile(backup_zip, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for abs_path, rel_name in files:
            zf.write(abs_path, arcname=rel_name)
    return backup_zip


def _validate_zip_member_name(name: str) -> PurePosixPath:
    normalized = name.replace("\\", "/")
    if normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
        raise ValueError(f"Unsafe absolute zip path: {name}")
    posix = PurePosixPath(normalized)
    if ".." in posix.parts:
        raise ValueError(f"Path traversal in zip archive: {name}")
    return posix


def extract_zip_safely(zip_bytes: bytes, local_path: Path) -> None:
    """Safely extract a downloaded .zip archive into local_path (single file or directory)."""
    with zipfile.ZipFile(io.BytesIO(zip_bytes), mode="r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise ValueError(f"Corrupted zip entry: {bad}")

        infos = [info for info in zf.infolist() if not info.is_dir()]
        if not infos:
            raise ValueError("Downloaded zip archive is empty")

        for info in infos:
            _validate_zip_member_name(info.filename)

        is_single_file_target = (
            local_path.is_file()
            or (not local_path.exists() and bool(local_path.suffix))
        )

        if is_single_file_target and len(infos) == 1:
            local_path.parent.mkdir(parents=True, exist_ok=True)
            local_path.write_bytes(zf.read(infos[0]))
            return

        local_path.mkdir(parents=True, exist_ok=True)
        resolved_root = local_path.resolve()
        for info in infos:
            rel_posix = _validate_zip_member_name(info.filename)
            dest = (local_path / Path(*rel_posix.parts)).resolve()
            if not dest.is_relative_to(resolved_root):
                raise ValueError(f"Zip entry escapes destination: {info.filename}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(zf.read(info))
