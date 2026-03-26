from fastapi.testclient import TestClient

from trainrail_api.main import app


def test_http_error_uses_standard_envelope(auth_headers: dict[str, str]) -> None:
    with TestClient(app) as client:
        response = client.get("/runs/run_missing", headers=auth_headers)
        assert response.status_code == 404
        body = response.json()
        assert body["error"] == "http_error"
        assert body["message"] == "Run not found"
        assert isinstance(body["details"], list)


def test_validation_error_uses_standard_envelope(auth_headers: dict[str, str]) -> None:
    with TestClient(app) as client:
        response = client.post("/runs", json={"model_name": "only_one_field"}, headers=auth_headers)
        assert response.status_code == 422
        body = response.json()
        assert body["error"] == "validation_error"
        assert body["message"] == "Invalid request payload"
        assert isinstance(body["details"], list)
        assert len(body["details"]) > 0
