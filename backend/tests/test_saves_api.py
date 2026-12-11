"""Integration tests for the SaveSync FastAPI backend."""

from __future__ import annotations

import hashlib
import io
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

API_KEY = "super-secret-test-key"


def _make_zip_bytes(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return buf.getvalue()


@pytest.fixture()
def client(tmp_path: Path) -> tuple[TestClient, Settings]:
    settings = Settings(
        api_key=API_KEY,
        data_dir=tmp_path / "data",
        max_upload_bytes=1024 * 1024,
        max_backups=2,
    )
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client, settings


def test_health_is_public(client: tuple[TestClient, Settings]) -> None:
    test_client, _ = client
    resp = test_client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_auth_rejects_missing_or_invalid_key(client: tuple[TestClient, Settings]) -> None:
    test_client, _ = client

    resp_missing = test_client.get("/api/v1/saves")
    assert resp_missing.status_code == 401

    resp_wrong = test_client.get("/api/v1/saves", headers={"X-API-Key": "wrong"})
    assert resp_wrong.status_code == 401


def test_upload_list_status_and_download_flow(client: tuple[TestClient, Settings]) -> None:
    test_client, _ = client
    headers = {"X-API-Key": API_KEY}

    # Initially empty
    resp_list = test_client.get("/api/v1/saves", headers=headers)
    assert resp_list.status_code == 200
    assert resp_list.json() == {"saves": []}

    # Status when not on server
    resp_status_missing = test_client.get(
        "/api/v1/saves/pokemon_platinum/status", headers=headers
    )
    assert resp_status_missing.status_code == 200
    assert resp_status_missing.json()["exists_on_server"] is False
    assert resp_status_missing.json()["sync_state"] == "NOT_ON_SERVER"

    # Upload save archive with matching SHA-256
    zip_bytes = _make_zip_bytes({"pokemon_platinum.sav": b"SAVE_DATA_V1"})
    expected_hash = hashlib.sha256(zip_bytes).hexdigest()

    resp_upload = test_client.post(
        "/api/v1/saves/pokemon_platinum",
        headers=headers,
        files={"file": ("pokemon_platinum.zip", zip_bytes, "application/zip")},
        data={
            "platform": "nds",
            "device_origin": "n3ds-xl",
            "timestamp": "2026-12-10T12:00:00Z",
            "sha256_hash": expected_hash,
        },
    )
    assert resp_upload.status_code == 200
    meta = resp_upload.json()
    assert meta["game_id"] == "pokemon_platinum"
    assert meta["platform"] == "nds"
    assert meta["device_origin"] == "n3ds-xl"
    assert meta["sha256_hash"] == expected_hash
    assert meta["timestamp"] == "2026-12-10T12:00:00Z"

    # List returns the uploaded game
    resp_list_after = test_client.get("/api/v1/saves", headers=headers)
    assert resp_list_after.status_code == 200
    assert len(resp_list_after.json()["saves"]) == 1

    # Status checks: IN_SYNC, DOWNLOAD_AVAILABLE, UPLOAD_RECOMMENDED, CONFLICT
    in_sync = test_client.get(
        "/api/v1/saves/pokemon_platinum/status",
        headers=headers,
        params={"local_hash": expected_hash, "local_timestamp": "2026-12-10T12:00:00Z"},
    ).json()
    assert in_sync["sync_state"] == "IN_SYNC"
    assert in_sync["cloud_newer"] is False

    older_local = test_client.get(
        "/api/v1/saves/pokemon_platinum/status",
        headers=headers,
        params={"local_hash": "0" * 64, "local_timestamp": "2026-12-10T11:00:00Z"},
    ).json()
    assert older_local["sync_state"] == "DOWNLOAD_AVAILABLE"
    assert older_local["cloud_newer"] is True

    newer_local = test_client.get(
        "/api/v1/saves/pokemon_platinum/status",
        headers=headers,
        params={"local_hash": "0" * 64, "local_timestamp": "2026-12-10T13:00:00Z"},
    ).json()
    assert newer_local["sync_state"] == "UPLOAD_RECOMMENDED"
    assert newer_local["cloud_newer"] is False

    conflict = test_client.get(
        "/api/v1/saves/pokemon_platinum/status",
        headers=headers,
        params={"local_hash": "0" * 64, "local_timestamp": "2026-12-10T12:00:00Z"},
    ).json()
    assert conflict["sync_state"] == "CONFLICT"

    # Download save and verify bytes + headers
    resp_dl = test_client.get("/api/v1/saves/pokemon_platinum", headers=headers)
    assert resp_dl.status_code == 200
    assert resp_dl.content == zip_bytes
    assert resp_dl.headers["X-Save-SHA256"] == expected_hash
    assert resp_dl.headers["X-Save-Platform"] == "nds"


def test_upload_rejects_hash_mismatch_and_zip_slip(
    client: tuple[TestClient, Settings],
) -> None:
    test_client, _ = client
    headers = {"X-API-Key": API_KEY}

    zip_bytes = _make_zip_bytes({"save.sav": b"VALID"})
    resp_bad_hash = test_client.post(
        "/api/v1/saves/zelda_oot3d",
        headers=headers,
        files={"file": ("save.zip", zip_bytes, "application/zip")},
        data={
            "platform": "3ds",
            "device_origin": "desktop-win",
            "sha256_hash": "f" * 64,
        },
    )
    assert resp_bad_hash.status_code == 400
    assert "SHA-256 mismatch" in resp_bad_hash.json()["detail"]

    malicious_zip = _make_zip_bytes({"../../evil.txt": b"pwn"})
    resp_zip_slip = test_client.post(
        "/api/v1/saves/zelda_oot3d",
        headers=headers,
        files={"file": ("evil.zip", malicious_zip, "application/zip")},
        data={"platform": "3ds", "device_origin": "desktop-win"},
    )
    assert resp_zip_slip.status_code == 400
    assert "Path traversal" in resp_zip_slip.json()["detail"]

    not_a_zip = test_client.post(
        "/api/v1/saves/zelda_oot3d",
        headers=headers,
        files={"file": ("fake.zip", b"not a zip file", "application/zip")},
        data={"platform": "3ds", "device_origin": "desktop-win"},
    )
    assert not_a_zip.status_code == 400


def test_server_rotates_backups_on_overwrite(client: tuple[TestClient, Settings]) -> None:
    test_client, settings = client
    headers = {"X-API-Key": API_KEY}

    for version in (1, 2, 3, 4):
        payload = _make_zip_bytes({"slot1.sav": f"V{version}".encode()})
        resp = test_client.post(
            "/api/v1/saves/metroid_fusion",
            headers=headers,
            files={"file": ("metroid.zip", payload, "application/zip")},
            data={"platform": "gba", "device_origin": "android-pixel"},
        )
        assert resp.status_code == 200

    backup_dir = settings.backups_dir / "metroid_fusion"
    backups = list(backup_dir.glob("metroid_fusion_*.bak.zip"))
    # max_backups=2 in fixture, so only 2 backups remain after 3 overwrites
    assert len(backups) == 2
