from fastapi.testclient import TestClient

from trainrail_api.main import app


def test_dataset_and_version_and_quality_report_flow(auth_headers: dict[str, str]) -> None:
    with TestClient(app) as client:
        create_dataset = client.post(
            "/datasets",
            json={"name": "support-dataset", "description": "customer support data"},
            headers=auth_headers,
        )
        assert create_dataset.status_code == 200
        dataset_payload = create_dataset.json()
        dataset_id = dataset_payload["dataset_id"]

        list_datasets = client.get("/datasets", headers=auth_headers)
        assert list_datasets.status_code == 200
        assert any(item["dataset_id"] == dataset_id for item in list_datasets.json())

        create_version = client.post(
            f"/datasets/{dataset_id}/versions",
            json={
                "source_uri": "s3://datasets/support/train.parquet",
                "schema_definition": {"columns": ["prompt", "response"]},
                "row_count": 12000,
            },
            headers=auth_headers,
        )
        assert create_version.status_code == 200
        version_payload = create_version.json()
        version_id = version_payload["dataset_version_id"]
        assert version_payload["content_hash"]

        get_version = client.get(f"/datasets/versions/{version_id}", headers=auth_headers)
        assert get_version.status_code == 200

        create_report = client.post(
            f"/datasets/versions/{version_id}/quality-report",
            json={
                "null_rate": 0.01,
                "schema_mismatch_count": 2,
                "duplicate_rate": 0.02,
                "quality_score": 93,
                "summary": {"notes": "mostly clean"},
            },
            headers=auth_headers,
        )
        assert create_report.status_code == 200
        report_payload = create_report.json()
        assert report_payload["dataset_version_id"] == version_id

        latest_report = client.get(
            f"/datasets/versions/{version_id}/quality-report", headers=auth_headers
        )
        assert latest_report.status_code == 200
        assert latest_report.json()["quality_score"] == 93


def test_run_creation_requires_existing_dataset_version(auth_headers: dict[str, str]) -> None:
    with TestClient(app) as client:
        response = client.post(
            "/runs",
            json={
                "model_name": "meta-llama/Llama-3-8B",
                "dataset_version_id": "dsv_missing",
                "compute_target": "aws-us-east-1",
                "trainer": "qlora-sft",
                "config": {},
            },
            headers=auth_headers,
        )
        assert response.status_code == 400
        payload = response.json()
        assert payload["error"] == "http_error"
        assert payload["message"] == "Dataset version not found"
