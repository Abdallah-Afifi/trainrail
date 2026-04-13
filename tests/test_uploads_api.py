from pathlib import Path

from fastapi.testclient import TestClient

from trainrail_api.main import app


def _tiny_png() -> bytes:
    return (
        b"\x89PNG\r\n\x1a\n"
        b"\x00\x00\x00\rIHDR"
        b"\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00"
        b"\x90wS\xde"
        b"\x00\x00\x00\x0bIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01"
        b"\r\n-\xb4"
        b"\x00\x00\x00\x00IEND\xaeB`\x82"
    )


def test_upload_allowed_png(auth_headers: dict[str, str], monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("TRAINRAIL_UPLOAD_DIR", str(tmp_path))

    with TestClient(app) as client:
        response = client.post(
            "/uploads/file",
            files={"file": ("image.png", _tiny_png(), "image/png")},
            headers=auth_headers,
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["extension"] == ".png"
    assert payload["size_bytes"] > 0
    saved = Path(payload["storage_path"])
    assert saved.exists()
    assert saved.read_bytes().startswith(b"\x89PNG")


def test_upload_blocks_non_whitelisted_extension(auth_headers: dict[str, str], monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("TRAINRAIL_UPLOAD_DIR", str(tmp_path))

    with TestClient(app) as client:
        response = client.post(
            "/uploads/file",
            files={"file": ("malware.exe", b"MZ\x00\x00", "application/octet-stream")},
            headers=auth_headers,
        )

    assert response.status_code == 400
    body = response.json()
    assert body["message"].startswith("Blocked file extension")


def test_upload_blocks_disguised_file_signature(auth_headers: dict[str, str], monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("TRAINRAIL_UPLOAD_DIR", str(tmp_path))

    with TestClient(app) as client:
        response = client.post(
            "/uploads/file",
            files={"file": ("model.safetensors", _tiny_png(), "application/octet-stream")},
            headers=auth_headers,
        )

    assert response.status_code == 400
    body = response.json()
    assert body["message"] == "File signature does not match the declared extension"
