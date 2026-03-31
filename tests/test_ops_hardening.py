from fastapi.testclient import TestClient

from trainrail_api.main import app


def test_request_id_header_present() -> None:
    with TestClient(app) as client:
        response = client.get("/health")
        assert response.status_code == 200
        assert response.headers.get("X-Request-ID")


def test_rate_limit_returns_429(auth_headers: dict[str, str], monkeypatch) -> None:
    monkeypatch.setenv("TRAINRAIL_RATE_LIMIT_PER_MIN", "1")

    with TestClient(app) as client:
        first = client.get("/metrics", headers=auth_headers)
        assert first.status_code == 200

        second = client.get("/metrics", headers=auth_headers)
        assert second.status_code == 429
        body = second.json()
        assert body["error"] == "http_error"
        assert body["message"] == "Rate limit exceeded"
