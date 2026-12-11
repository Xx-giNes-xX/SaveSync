"""REST endpoints for listing, checking status, uploading, and downloading saves."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse

from app.auth import require_api_key
from app.config import Settings
from app.database import SaveDatabase
from app.models import (
    SaveMetadata,
    SavesListResponse,
    SaveStatusResponse,
    SyncState,
)
from app.storage import (
    format_utc_timestamp,
    get_archive_path,
    parse_utc_timestamp,
    save_archive_with_backup,
    validate_and_hash_zip,
    validate_game_id,
    validate_platform,
)

router = APIRouter(
    prefix="/api/v1/saves",
    tags=["saves"],
    dependencies=[Depends(require_api_key)],
)


def _get_settings(request: Request) -> Settings:
    return request.app.state.settings


def _get_db(request: Request) -> SaveDatabase:
    return request.app.state.db


@router.get("", response_model=SavesListResponse)
def list_saves(db: SaveDatabase = Depends(_get_db)) -> SavesListResponse:
    """List all savegame metadata records stored on the server."""
    return SavesListResponse(saves=db.list_saves())


@router.get("/{game_id}/status", response_model=SaveStatusResponse)
def get_save_status(
    game_id: str,
    local_hash: str | None = Query(default=None, description="Local SHA-256 hex digest"),
    local_timestamp: str | None = Query(
        default=None,
        description="Local last-modified UTC ISO-8601 timestamp",
    ),
    db: SaveDatabase = Depends(_get_db),
) -> SaveStatusResponse:
    """Compare local save state against the latest cloud record."""
    validated_id = validate_game_id(game_id)
    server_meta = db.get_save(validated_id)

    if server_meta is None:
        sync_state = (
            SyncState.UPLOAD_RECOMMENDED
            if (local_hash or local_timestamp)
            else SyncState.NOT_ON_SERVER
        )
        return SaveStatusResponse(
            game_id=validated_id,
            exists_on_server=False,
            sync_state=sync_state,
            cloud_newer=False,
            server_metadata=None,
        )

    if local_hash and local_hash.strip().lower() == server_meta.sha256_hash.lower():
        return SaveStatusResponse(
            game_id=validated_id,
            exists_on_server=True,
            sync_state=SyncState.IN_SYNC,
            cloud_newer=False,
            server_metadata=server_meta,
        )

    if local_timestamp is None:
        return SaveStatusResponse(
            game_id=validated_id,
            exists_on_server=True,
            sync_state=SyncState.DOWNLOAD_AVAILABLE,
            cloud_newer=True,
            server_metadata=server_meta,
        )

    local_dt = parse_utc_timestamp(local_timestamp)
    server_dt = parse_utc_timestamp(server_meta.timestamp)

    if server_dt > local_dt:
        sync_state = SyncState.DOWNLOAD_AVAILABLE
        cloud_newer = True
    elif local_dt > server_dt:
        sync_state = SyncState.UPLOAD_RECOMMENDED
        cloud_newer = False
    else:
        sync_state = SyncState.CONFLICT
        cloud_newer = False

    return SaveStatusResponse(
        game_id=validated_id,
        exists_on_server=True,
        sync_state=sync_state,
        cloud_newer=cloud_newer,
        server_metadata=server_meta,
    )


@router.post("/{game_id}", response_model=SaveMetadata)
async def upload_save(
    game_id: str,
    file: UploadFile = File(..., description="ZIP archive containing game save files"),
    platform: str = Form(..., description="Platform identifier (e.g. 3ds, nds, gba, snes)"),
    device_origin: str = Form(..., description="Originating device identifier"),
    timestamp: str | None = Form(default=None, description="Client UTC ISO-8601 timestamp"),
    sha256_hash: str | None = Form(
        default=None,
        description="Optional expected SHA-256 hex digest of the uploaded .zip",
    ),
    settings: Settings = Depends(_get_settings),
    db: SaveDatabase = Depends(_get_db),
) -> SaveMetadata:
    """Receive a .zip save archive, verify integrity/SHA-256, and update metadata."""
    validated_id = validate_game_id(game_id)
    validated_platform = validate_platform(platform)
    cleaned_device = device_origin.strip()
    if not cleaned_device or len(cleaned_device) > 64:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="device_origin must be between 1 and 64 characters.",
        )

    now_utc = datetime.now(timezone.utc)
    effective_ts = (
        format_utc_timestamp(parse_utc_timestamp(timestamp))
        if timestamp and timestamp.strip()
        else format_utc_timestamp(now_utc)
    )

    raw_bytes = await file.read()
    computed_hash = validate_and_hash_zip(
        raw_bytes=raw_bytes,
        max_upload_bytes=settings.max_upload_bytes,
        expected_sha256=sha256_hash,
    )

    save_archive_with_backup(settings, validated_id, raw_bytes)

    metadata = SaveMetadata(
        game_id=validated_id,
        platform=validated_platform,
        timestamp=effective_ts,
        sha256_hash=computed_hash,
        device_origin=cleaned_device,
        size_bytes=len(raw_bytes),
        updated_at=format_utc_timestamp(now_utc),
    )
    return db.upsert_save(metadata)


@router.get("/{game_id}")
def download_save(
    game_id: str,
    settings: Settings = Depends(_get_settings),
    db: SaveDatabase = Depends(_get_db),
) -> FileResponse:
    """Download the latest .zip archive for the requested game_id."""
    validated_id = validate_game_id(game_id)
    metadata = db.get_save(validated_id)
    archive_path = get_archive_path(settings, validated_id)

    if metadata is None or not archive_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No save archive found for game_id '{validated_id}'.",
        )

    headers = {
        "X-Save-SHA256": metadata.sha256_hash,
        "X-Save-Timestamp": metadata.timestamp,
        "X-Save-Platform": metadata.platform,
        "X-Save-Device": metadata.device_origin,
    }
    return FileResponse(
        path=archive_path,
        media_type="application/zip",
        filename=f"{validated_id}.zip",
        headers=headers,
    )
