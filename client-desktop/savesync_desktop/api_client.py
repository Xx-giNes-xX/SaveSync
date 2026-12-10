"""REST API client for SaveSync Desktop."""

from __future__ import annotations

import hashlib
from typing import Any

import httpx

from savesync_desktop.config import DesktopConfig, GameMapping


class SaveSyncApiClient:
    """Thin HTTP client speaking the SaveSync v1 REST contract."""

    def __init__(self, config: DesktopConfig, client: httpx.Client | None = None) -> None:
        self._config = config
        self._owns_client = client is None
        self._client = client or httpx.Client(
            base_url=config.server_url,
            headers={"X-API-Key": config.api_key},
            verify=config.verify_tls,
            timeout=30.0,
        )

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def get_status(
        self,
        game_id: str,
        local_hash: str | None = None,
        local_timestamp: str | None = None,
    ) -> dict[str, Any]:
        params: dict[str, str] = {}
        if local_hash:
            params["local_hash"] = local_hash
        if local_timestamp:
            params["local_timestamp"] = local_timestamp

        resp = self._client.get(f"/api/v1/saves/{game_id}/status", params=params)
        resp.raise_for_status()
        return resp.json()

    def upload_save(
        self,
        game: GameMapping,
        zip_bytes: bytes,
        zip_sha256: str,
        local_timestamp: str | None,
    ) -> dict[str, Any]:
        data: dict[str, str] = {
            "platform": game.platform,
            "device_origin": self._config.device_id,
            "sha256_hash": zip_sha256,
        }
        if local_timestamp:
            data["timestamp"] = local_timestamp

        resp = self._client.post(
            f"/api/v1/saves/{game.game_id}",
            files={"file": (f"{game.game_id}.zip", zip_bytes, "application/zip")},
            data=data,
        )
        resp.raise_for_status()
        return resp.json()

    def download_save(self, game_id: str) -> tuple[bytes, str | None, str | None]:
        resp = self._client.get(f"/api/v1/saves/{game_id}")
        resp.raise_for_status()
        raw_bytes = resp.content
        expected_sha = resp.headers.get("X-Save-SHA256")
        server_ts = resp.headers.get("X-Save-Timestamp")

        if expected_sha:
            actual_sha = hashlib.sha256(raw_bytes).hexdigest().lower()
            if actual_sha != expected_sha.strip().lower():
                raise ValueError(
                    f"Downloaded SHA-256 mismatch for {game_id}: "
                    f"expected {expected_sha}, got {actual_sha}"
                )
        return raw_bytes, expected_sha, server_ts
