from fastapi.testclient import TestClient
from datetime import datetime, timedelta, timezone
from sqlmodel import Session

from trainrail_api.db import engine
from trainrail_api.main import app
from trainrail_api.models.environment_preset import EnvironmentPreset


def test_environment_profile_version_and_validation_flow(auth_headers: dict[str, str]) -> None:
    with TestClient(app) as client:
        create_profile = client.post(
            "/environments/profiles",
            json={"name": "pytorch-research", "description": "Stable research runtime"},
            headers=auth_headers,
        )
        assert create_profile.status_code == 200
        profile_payload = create_profile.json()
        profile_id = profile_payload["environment_profile_id"]

        list_profiles = client.get("/environments/profiles", headers=auth_headers)
        assert list_profiles.status_code == 200
        assert any(item["environment_profile_id"] == profile_id for item in list_profiles.json())

        create_version = client.post(
            f"/environments/profiles/{profile_id}/versions",
            json={
                "version_label": "v1.0.0",
                "framework": "pytorch-2.2",
                "cuda_version": "12.1",
                "python_version": "3.11",
                "toolchain": {"transformers": "4.40", "accelerate": "0.29"},
            },
            headers=auth_headers,
        )
        assert create_version.status_code == 200
        version_payload = create_version.json()
        version_id = version_payload["environment_profile_version_id"]
        assert version_payload["content_hash"]

        validate_pass = client.post(
            f"/environments/versions/{version_id}/validate",
            json={
                "runtime_cuda_version": "12.1.1",
                "runtime_python_version": "3.11.9",
                "installed_packages": {
                    "torch": "2.2.2",
                    "transformers": "4.40.2",
                    "accelerate": "0.29.1",
                },
            },
            headers=auth_headers,
        )
        assert validate_pass.status_code == 200
        pass_payload = validate_pass.json()
        assert pass_payload["result"] == "pass"
        assert pass_payload["score"] == 100

        validate_fail = client.post(
            f"/environments/versions/{version_id}/validate",
            json={
                "runtime_cuda_version": "11.8",
                "runtime_python_version": "3.10.13",
                "installed_packages": {
                    "torch": "2.1.0",
                    "transformers": "4.39.0",
                },
            },
            headers=auth_headers,
        )
        assert validate_fail.status_code == 200
        fail_payload = validate_fail.json()
        assert fail_payload["result"] == "fail"
        assert fail_payload["score"] < 100
        assert len(fail_payload["remediation"]) >= 1

        validation_history = client.get(
            f"/environments/versions/{version_id}/validations",
            headers=auth_headers,
        )
        assert validation_history.status_code == 200
        history_payload = validation_history.json()
        assert history_payload["total"] == 2
        assert history_payload["offset"] == 0
        assert history_payload["next_offset"] is None
        assert len(history_payload["items"]) == 2
        assert history_payload["items"][0]["environment_profile_version_id"] == version_id
        assert history_payload["items"][0]["result"] in {"pass", "fail"}
        assert isinstance(history_payload["items"][0]["checks"], list)
        assert isinstance(history_payload["items"][0]["remediation"], list)

        filtered_history = client.get(
            f"/environments/versions/{version_id}/validations?result=pass",
            headers=auth_headers,
        )
        assert filtered_history.status_code == 200
        filtered_payload = filtered_history.json()
        assert filtered_payload["total"] == 1
        assert len(filtered_payload["items"]) == 1
        assert filtered_payload["items"][0]["result"] == "pass"

        limited_history = client.get(
            f"/environments/versions/{version_id}/validations?limit=1",
            headers=auth_headers,
        )
        assert limited_history.status_code == 200
        limited_payload = limited_history.json()
        assert limited_payload["total"] == 2
        assert limited_payload["limit"] == 1
        assert limited_payload["offset"] == 0
        assert limited_payload["next_offset"] == 1
        assert len(limited_payload["items"]) == 1

        offset_history = client.get(
            f"/environments/versions/{version_id}/validations?offset=1&limit=1",
            headers=auth_headers,
        )
        assert offset_history.status_code == 200
        offset_payload = offset_history.json()
        assert offset_payload["total"] == 2
        assert offset_payload["offset"] == 1
        assert offset_payload["next_offset"] is None
        assert len(offset_payload["items"]) == 1
        assert offset_payload["items"][0]["result"] == "pass"

        since_str = (datetime.now(timezone.utc) - timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        since_history = client.get(
            f"/environments/versions/{version_id}/validations?since={since_str}",
            headers=auth_headers,
        )
        assert since_history.status_code == 200
        assert since_history.json()["total"] == 2

        asc_history = client.get(
            f"/environments/versions/{version_id}/validations?sort=asc",
            headers=auth_headers,
        )
        assert asc_history.status_code == 200
        asc_payload = asc_history.json()
        assert asc_payload["total"] == 2
        assert asc_payload["items"][0]["result"] == "pass"

        summary_response = client.get(
            f"/environments/versions/{version_id}/validation-summary",
            headers=auth_headers,
        )
        assert summary_response.status_code == 200
        summary_payload = summary_response.json()
        assert summary_payload["environment_profile_version_id"] == version_id
        assert summary_payload["total_validations"] == 2
        assert summary_payload["pass_count"] == 1
        assert summary_payload["fail_count"] == 1
        assert summary_payload["latest_result"] in {"pass", "fail"}
        assert isinstance(summary_payload["average_score"], float)
        assert isinstance(summary_payload["median_score"], float)


def test_environment_version_not_found(auth_headers: dict[str, str]) -> None:
    with TestClient(app) as client:
        response = client.post(
            "/environments/versions/epv_missing/validate",
            json={"runtime_cuda_version": "12.1", "runtime_python_version": "3.11"},
            headers=auth_headers,
        )
        assert response.status_code == 404
        payload = response.json()
        assert payload["error"] == "http_error"
        assert payload["message"] == "Environment profile version not found"

        history_response = client.get(
            "/environments/versions/epv_missing/validations",
            headers=auth_headers,
        )
        assert history_response.status_code == 404
        history_payload = history_response.json()
        assert history_payload["error"] == "http_error"
        assert history_payload["message"] == "Environment profile version not found"

        summary_response = client.get(
            "/environments/versions/epv_missing/validation-summary",
            headers=auth_headers,
        )
        assert summary_response.status_code == 404
        summary_payload = summary_response.json()
        assert summary_payload["error"] == "http_error"
        assert summary_payload["message"] == "Environment profile version not found"


def test_run_creation_requires_validated_environment_profile(auth_headers: dict[str, str]) -> None:
    with TestClient(app) as client:
        dataset_response = client.post(
            "/datasets",
            json={"name": "env-check-dataset", "description": "env policy checks"},
            headers=auth_headers,
        )
        assert dataset_response.status_code == 200
        dataset_id = dataset_response.json()["dataset_id"]

        version_response = client.post(
            f"/datasets/{dataset_id}/versions",
            json={
                "source_uri": "s3://datasets/env-check/train.parquet",
                "schema_definition": {"columns": ["prompt", "response"]},
                "row_count": 200,
            },
            headers=auth_headers,
        )
        assert version_response.status_code == 200
        dataset_version_id = version_response.json()["dataset_version_id"]

        missing_env_response = client.post(
            "/runs",
            json={
                "model_name": "meta-llama/Llama-3-8B",
                "dataset_version_id": dataset_version_id,
                "compute_target": "aws-us-east-1",
                "trainer": "qlora-sft",
                "config": {},
            },
            headers=auth_headers,
        )
        assert missing_env_response.status_code == 400
        assert missing_env_response.json()["message"] == "Validated environment profile version is required"

        profile_response = client.post(
            "/environments/profiles",
            json={"name": "policy-profile", "description": "policy test"},
            headers=auth_headers,
        )
        assert profile_response.status_code == 200
        profile_id = profile_response.json()["environment_profile_id"]

        profile_version_response = client.post(
            f"/environments/profiles/{profile_id}/versions",
            json={
                "version_label": "v1.0.0",
                "framework": "pytorch-2.2",
                "cuda_version": "12.1",
                "python_version": "3.11",
                "toolchain": {"transformers": "4.40"},
            },
            headers=auth_headers,
        )
        assert profile_version_response.status_code == 200
        env_version_id = profile_version_response.json()["environment_profile_version_id"]

        unvalidated_env_response = client.post(
            "/runs",
            json={
                "model_name": "meta-llama/Llama-3-8B",
                "dataset_version_id": dataset_version_id,
                "compute_target": "aws-us-east-1",
                "trainer": "qlora-sft",
                "config": {},
                "environment_profile_version_id": env_version_id,
            },
            headers=auth_headers,
        )
        assert unvalidated_env_response.status_code == 400
        assert (
            unvalidated_env_response.json()["message"]
            == "Environment profile version must be validated before run creation"
        )


def test_profile_drift_analysis(auth_headers: dict[str, str]) -> None:
    """Test drift detection by analyzing validation success rate over time."""
    with TestClient(app) as client:
        # Create profile
        create_profile = client.post(
            "/environments/profiles",
            json={"name": "drift-detection-test", "description": "Test drift detection"},
            headers=auth_headers,
        )
        assert create_profile.status_code == 200
        profile_id = create_profile.json()["environment_profile_id"]

        # Create profile version
        create_version = client.post(
            f"/environments/profiles/{profile_id}/versions",
            json={
                "version_label": "v1.0.0",
                "framework": "pytorch-2.2",
                "cuda_version": "12.1",
                "python_version": "3.11",
                "toolchain": {"transformers": "4.40"},
            },
            headers=auth_headers,
        )
        assert create_version.status_code == 200
        version_id = create_version.json()["environment_profile_version_id"]

        # Create several validation passes (stable state)
        for i in range(5):
            validate = client.post(
                f"/environments/versions/{version_id}/validate",
                json={
                    "runtime_cuda_version": "12.1.1",
                    "runtime_python_version": "3.11.9",
                    "installed_packages": {
                        "torch": "2.2.2",
                        "transformers": "4.40.2",
                    },
                },
                headers=auth_headers,
            )
            assert validate.status_code == 200
            assert validate.json()["result"] == "pass"

        # Create several validation failures (drift state)
        for i in range(3):
            validate = client.post(
                f"/environments/versions/{version_id}/validate",
                json={
                    "runtime_cuda_version": "11.8",
                    "runtime_python_version": "3.10",
                    "installed_packages": {
                        "torch": "2.1.0",
                        "transformers": "4.39.0",
                    },
                },
                headers=auth_headers,
            )
            assert validate.status_code == 200
            assert validate.json()["result"] == "fail"

        # Test drift analysis endpoint
        drift_response = client.get(
            f"/environments/profiles/{profile_id}/drift-analysis",
            headers=auth_headers,
        )
        assert drift_response.status_code == 200
        drift_payload = drift_response.json()

        # Verify response structure
        assert "profile_id" in drift_payload
        assert drift_payload["profile_id"] == profile_id
        assert "profile_name" in drift_payload
        assert "current_success_rate" in drift_payload
        assert "drift_detected" in drift_payload
        assert "drift_confidence" in drift_payload
        assert "remediation_steps" in drift_payload
        assert "validation_records_7d" in drift_payload
        assert "total_validations_7d" in drift_payload

        # Verify data types
        assert isinstance(drift_payload["current_success_rate"], float)
        assert isinstance(drift_payload["drift_detected"], bool)
        assert isinstance(drift_payload["drift_confidence"], float)
        assert isinstance(drift_payload["likely_cause"], str) or drift_payload["likely_cause"] is None
        assert isinstance(drift_payload["remediation_steps"], list)
        assert isinstance(drift_payload["validation_records_7d"], int)
        assert isinstance(drift_payload["total_validations_7d"], int)

        # Verify drift confidence is in valid range
        assert 0.0 <= drift_payload["drift_confidence"] <= 1.0

        # Verify success rates are reasonable
        assert 0.0 <= drift_payload["current_success_rate"] <= 1.0


def test_profile_drift_analysis_not_found(auth_headers: dict[str, str]) -> None:
    """Test drift analysis endpoint with non-existent profile."""
    with TestClient(app) as client:
        drift_response = client.get(
            "/environments/profiles/ep_missing/drift-analysis",
            headers=auth_headers,
        )
        assert drift_response.status_code == 404
        payload = drift_response.json()
        assert payload["error"] == "http_error"
        assert "not found" in payload["message"].lower()


def test_environment_recommend_supports_dataset_file_inference(
    auth_headers: dict[str, str],
    tmp_path,
) -> None:
    with Session(engine) as session:
        session.add(
            EnvironmentPreset(
                name="preset-testing-a10",
                description="Testing preset",
                hardware_tier="TESTING",
                framework="pytorch",
                framework_version="2.2",
                cuda_version="12.1",
                python_version="3.11",
                min_cpu_count=4,
                recommended_cpu_count=8,
                min_ram_gb=16,
                recommended_ram_gb=24,
                min_vram_gb=12,
                recommended_vram_gb=24,
                num_gpus=1,
                supports_distributed=True,
                package_constraints_json='{"torch": ">=2.2"}',
                compatible_executors_json='["container", "distributed"]',
                compatible_templates_json='["sft", "dpo"]',
                is_active=True,
            )
        )
        session.commit()

    dataset_file = tmp_path / "train.jsonl"
    dataset_file.write_text("hello\n" * 500, encoding="utf-8")

    with TestClient(app) as client:
        response = client.post(
            "/environments/recommend",
            json={
                "model_family": "llama-2-7b",
                "recipe_type": "sft",
                "dataset_file_path": str(dataset_file),
                "training_strategy": "lora",
                "preferred_executor": "distributed",
            },
            headers=auth_headers,
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["model_family"] == "llama-2-7b"
    assert "Dataset size used for sizing" in payload["reasoning"]
