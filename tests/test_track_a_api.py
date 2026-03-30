from fastapi.testclient import TestClient

from trainrail_api.main import app


def _create_validated_environment_profile(client: TestClient, auth_headers: dict[str, str]) -> str:
    profile_response = client.post(
        "/environments/profiles",
        json={"name": "track-a-env", "description": "Track A test profile"},
        headers=auth_headers,
    )
    assert profile_response.status_code == 200
    profile_id = profile_response.json()["environment_profile_id"]

    version_response = client.post(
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
    assert version_response.status_code == 200
    version_id = version_response.json()["environment_profile_version_id"]

    validate_response = client.post(
        f"/environments/versions/{version_id}/validate",
        json={
            "runtime_cuda_version": "12.1.2",
            "runtime_python_version": "3.11.9",
            "installed_packages": {
                "torch": "2.2.2",
                "transformers": "4.40.2",
            },
        },
        headers=auth_headers,
    )
    assert validate_response.status_code == 200
    assert validate_response.json()["result"] == "pass"
    return version_id


def _create_dataset_version(
    client: TestClient,
    auth_headers: dict[str, str],
    name: str,
    columns: list[str],
    row_count: int,
) -> str:
    dataset_response = client.post(
        "/datasets",
        json={"name": name, "description": "Track A dataset"},
        headers=auth_headers,
    )
    assert dataset_response.status_code == 200
    dataset_id = dataset_response.json()["dataset_id"]

    version_response = client.post(
        f"/datasets/{dataset_id}/versions",
        json={
            "source_uri": f"s3://datasets/{name}/train.parquet",
            "schema_definition": {"columns": columns},
            "row_count": row_count,
        },
        headers=auth_headers,
    )
    assert version_response.status_code == 200
    return version_response.json()["dataset_version_id"]


def test_dataset_readiness_auto_generated(auth_headers: dict[str, str]) -> None:
    with TestClient(app) as client:
        version_id = _create_dataset_version(
            client,
            auth_headers,
            name="track-a-readiness-low",
            columns=["text"],
            row_count=120,
        )

        readiness_response = client.get(f"/datasets/versions/{version_id}/readiness", headers=auth_headers)
        assert readiness_response.status_code == 200
        readiness_payload = readiness_response.json()
        assert readiness_payload["dataset_version_id"] == version_id
        assert readiness_payload["readiness_score"] < 85
        assert isinstance(readiness_payload["issue_categories"], list)
        assert readiness_payload["quality_report_id"] is not None

        quality_response = client.get(
            f"/datasets/versions/{version_id}/quality-report",
            headers=auth_headers,
        )
        assert quality_response.status_code == 200
        assert quality_response.json()["summary"].get("readiness_score") is not None


def test_config_recommendation_and_dry_run_guardrails(auth_headers: dict[str, str]) -> None:
    with TestClient(app) as client:
        version_id = _create_dataset_version(
            client,
            auth_headers,
            name="track-a-guardrail",
            columns=["prompt", "response"],
            row_count=5000,
        )
        env_version_id = _create_validated_environment_profile(client, auth_headers)

        recommend_response = client.post(
            "/runs/recommend-config",
            json={
                "model_name": "meta-llama/Llama-3-8B",
                "dataset_version_id": version_id,
                "template_type": "dpo",
                "budget_tier": "medium",
            },
            headers=auth_headers,
        )
        assert recommend_response.status_code == 200
        recommend_payload = recommend_response.json()
        assert recommend_payload["trainer"] == "dpo"
        assert recommend_payload["recommended_config"]["beta"] == 0.1
        assert recommend_payload["recommended_config"]["reference_model"] == "meta-llama/Llama-3-8B"

        dry_run_response = client.post(
            "/runs/dry-run-validation",
            json={
                "dataset_version_id": version_id,
                "template_type": "dpo",
                "trainer": "dpo",
                "environment_profile_version_id": env_version_id,
                "guardrail_mode": "block",
                "config": {
                    "epochs": 1,
                    "beta": 0.1,
                    "reference_model": "meta-llama/Llama-3-8B",
                    "batch_size": 64,
                    "executor_backend": "cluster",
                },
            },
            headers=auth_headers,
        )
        assert dry_run_response.status_code == 200
        dry_payload = dry_run_response.json()
        assert dry_payload["result"] == "block"
        assert dry_payload["risk_score"] >= 70
        assert any("Unsupported executor backend" in issue for issue in dry_payload["issues"])


def test_quick_launch_recipe_success_and_block(auth_headers: dict[str, str]) -> None:
    with TestClient(app) as client:
        version_id = _create_dataset_version(
            client,
            auth_headers,
            name="track-a-quick-launch",
            columns=["prompt", "response"],
            row_count=12000,
        )
        env_version_id = _create_validated_environment_profile(client, auth_headers)

        success_response = client.post(
            "/runs/quick-launch",
            json={
                "model_name": "meta-llama/Llama-3-8B",
                "dataset_version_id": version_id,
                "goal": "chat_sft",
                "budget_tier": "small",
                "environment_profile_version_id": env_version_id,
                "guardrail_mode": "block",
            },
            headers=auth_headers,
        )
        assert success_response.status_code == 200
        success_payload = success_response.json()
        assert success_payload["template_type"] == "sft"
        assert success_payload["trainer"] == "qlora-sft"
        assert success_payload["training_template_id"].startswith("tmpl_")

        template_response = client.get(
            f"/templates/{success_payload['training_template_id']}",
            headers=auth_headers,
        )
        assert template_response.status_code == 200

        blocked_response = client.post(
            "/runs/quick-launch",
            json={
                "model_name": "meta-llama/Llama-3-8B",
                "dataset_version_id": version_id,
                "goal": "alignment_dpo",
                "budget_tier": "medium",
                "environment_profile_version_id": env_version_id,
                "guardrail_mode": "block",
                "config_overrides": {
                    "executor_backend": "cluster",
                    "batch_size": 64,
                },
            },
            headers=auth_headers,
        )
        assert blocked_response.status_code == 400
        assert "Quick launch blocked by guardrails" in blocked_response.json()["message"]


def test_quick_launch_requires_environment_profile_version_id(
    auth_headers: dict[str, str],
) -> None:
    with TestClient(app) as client:
        version_id = _create_dataset_version(
            client,
            auth_headers,
            name="track-a-env-profile-validation",
            columns=["prompt", "response"],
            row_count=12000,
        )

        blocked_response = client.post(
            "/runs/quick-launch",
            json={
                "model_name": "meta-llama/Llama-3-8B",
                "dataset_version_id": version_id,
                "goal": "chat_sft",
                "budget_tier": "small",
                "guardrail_mode": "block",
            },
            headers=auth_headers,
        )
        assert blocked_response.status_code == 422
        details = blocked_response.json().get("details")
        assert isinstance(details, list)
        assert any(
            issue.get("loc") == ["body", "environment_profile_version_id"]
            for issue in details
        )


def test_preference_optimization_dry_run_detects_missing_preference_weight(
    auth_headers: dict[str, str],
) -> None:
    with TestClient(app) as client:
        version_id = _create_dataset_version(
            client,
            auth_headers,
            name="track-a-pref-opt-guardrails",
            columns=["prompt", "chosen", "rejected"],
            row_count=6000,
        )
        env_version_id = _create_validated_environment_profile(client, auth_headers)

        dry_run_response = client.post(
            "/runs/dry-run-validation",
            json={
                "dataset_version_id": version_id,
                "template_type": "preference_optimization",
                "trainer": "preference-optimization",
                "environment_profile_version_id": env_version_id,
                "guardrail_mode": "block",
                "config": {
                    "epochs": 1,
                    "executor_backend": "container",
                },
            },
            headers=auth_headers,
        )
        assert dry_run_response.status_code == 200
        payload = dry_run_response.json()
        assert payload["result"] == "warn"
        assert "Missing preference optimization config: preference_weight" in payload["issues"]
