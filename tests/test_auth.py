from fastapi.testclient import TestClient

from trainrail_api.main import app


def test_protected_endpoint_requires_api_key() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/runs",
            json={
                "model_name": "meta-llama/Llama-3-8B",
                "dataset_uri": "s3://datasets/alpaca-v1",
                "compute_target": "aws-us-east-1",
                "trainer": "qlora-sft",
                "config": {},
            },
        )
        assert response.status_code == 401
        body = response.json()
        assert body["error"] == "http_error"
        assert body["message"] == "Unauthorized"
