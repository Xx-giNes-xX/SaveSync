"""Pydantic models for SaveSync API requests and responses."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class SyncState(str, Enum):
    """Synchronization status returned by GET /api/v1/saves/{game_id}/status."""

    IN_SYNC = "IN_SYNC"
    DOWNLOAD_AVAILABLE = "DOWNLOAD_AVAILABLE"
    UPLOAD_RECOMMENDED = "UPLOAD_RECOMMENDED"
    NOT_ON_SERVER = "NOT_ON_SERVER"
    CONFLICT = "CONFLICT"


class HealthResponse(BaseModel):
    status: str = "ok"
    version: str = "1.0.0"


class SaveMetadata(BaseModel):
    game_id: str = Field(..., examples=["pokemon_platinum"])
    platform: str = Field(..., examples=["nds"])
    timestamp: str = Field(..., description="UTC ISO-8601 timestamp")
    sha256_hash: str = Field(..., min_length=64, max_length=64)
    device_origin: str = Field(..., examples=["n3ds-xl"])
    size_bytes: int = Field(..., ge=0)
    updated_at: str = Field(..., description="Server receipt UTC ISO-8601 timestamp")


class SavesListResponse(BaseModel):
    saves: list[SaveMetadata]


class SaveStatusResponse(BaseModel):
    game_id: str
    exists_on_server: bool
    sync_state: SyncState
    cloud_newer: bool
    server_metadata: SaveMetadata | None = None
