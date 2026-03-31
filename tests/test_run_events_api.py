from fastapi.testclient import TestClient

from trainrail_api.main import app


def test_run_events_404_for_missing_run(auth_headers: dict[str, str]) -> None:
    with TestClient(app) as client:
        response = client.get("/runs/run_missing/events", headers=auth_headers)
        assert response.status_code == 404
        body = response.json()
        assert body["error"] == "http_error"
        assert body["message"] == "Run not found"
