from fastapi.testclient import TestClient

from trainrail_api.main import app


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
