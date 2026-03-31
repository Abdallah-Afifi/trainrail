import json

from fastapi.testclient import TestClient

from trainrail_api.main import app


def test_preflight_returns_score(auth_headers: dict[str, str]) -> None:
    with TestClient(app) as client:
        response = client.post(
            "/preflight",
            json={
                "instance_type": "g5.2xlarge",
                "image": "nvidia/cuda:12.1.0-runtime-ubuntu22.04",
                "framework": "pytorch-2.2",
                "script_path": "train.py",
            },
            headers=auth_headers,
        )
        assert response.status_code == 200
        payload = response.json()
        assert payload["result"] in {"pass", "fail"}
        assert isinstance(payload["score"], int)
        assert 0 <= payload["score"] <= 100
        assert len(payload["checks"]) == 4


def test_create_run_and_fetch_status_and_lineage(auth_headers: dict[str, str]) -> None:
    with TestClient(app) as client:
        dataset_response = client.post(
            "/datasets",
            json={"name": "support-dataset", "description": "Support fine-tuning data"},
            headers=auth_headers,
        )
        assert dataset_response.status_code == 200
        dataset_id = dataset_response.json()["dataset_id"]

        version_response = client.post(
            f"/datasets/{dataset_id}/versions",
            json={
                "source_uri": "s3://datasets/alpaca-v1",
                "schema_definition": {"columns": ["instruction", "output"]},
                "row_count": 1000,
            },
            headers=auth_headers,
        )
        assert version_response.status_code == 200
        version_id = version_response.json()["dataset_version_id"]

        env_profile_response = client.post(
            "/environments/profiles",
            json={"name": "pytorch-research", "description": "Research profile"},
            headers=auth_headers,
        )
        assert env_profile_response.status_code == 200
        env_profile_id = env_profile_response.json()["environment_profile_id"]

        env_version_response = client.post(
            f"/environments/profiles/{env_profile_id}/versions",
            json={
                "version_label": "v1.0.0",
                "framework": "pytorch-2.2",
                "cuda_version": "12.1",
                "python_version": "3.11",
                "toolchain": {"transformers": "4.40"},
            },
            headers=auth_headers,
        )
        assert env_version_response.status_code == 200
        env_version_id = env_version_response.json()["environment_profile_version_id"]

        env_validate_response = client.post(
            f"/environments/versions/{env_version_id}/validate",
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
        assert env_validate_response.status_code == 200
        assert env_validate_response.json()["result"] == "pass"

        template_response = client.post(
            "/templates",
            json={
                "name": "sft-default-v1",
                "template_type": "sft",
                "required_config_keys": ["epochs", "lr"],
                "allowed_trainers": ["qlora-sft"],
                "description": "SFT baseline template",
            },
            headers=auth_headers,
        )
        assert template_response.status_code == 200
        template_id = template_response.json()["training_template_id"]

        create_response = client.post(
            "/runs",
            json={
                "model_name": "meta-llama/Llama-3-8B",
                "dataset_version_id": version_id,
                "compute_target": "aws-us-east-1",
                "trainer": "qlora-sft",
                "config": {"lr": 1e-4, "epochs": 1},
                "environment_profile_version_id": env_version_id,
                "training_template_id": template_id,
            },
            headers=auth_headers,
        )
        assert create_response.status_code == 200
        run_payload = create_response.json()
        run_id = run_payload["run_id"]

        run_response = client.get(f"/runs/{run_id}", headers=auth_headers)
        assert run_response.status_code == 200
        assert run_response.json()["status"] in {
            "queued",
            "provisioning",
            "running",
            "succeeded",
            "failed",
        }

        lineage_response = client.get(f"/lineage/{run_id}", headers=auth_headers)
        assert lineage_response.status_code == 200
        lineage_payload = lineage_response.json()
        assert lineage_payload["run_id"] == run_id
        assert lineage_payload["dataset_version_id"] == version_id
        assert lineage_payload["environment_profile_version_id"] == env_version_id
        assert lineage_payload["environment_profile_hash"]
        assert lineage_payload["training_template_id"] == template_id
        assert lineage_payload["training_template_type"] == "sft"
        assert lineage_payload["dataset_content_hash"]
        assert lineage_payload["dataset_hash"]
        assert lineage_payload["config_hash"]
        assert isinstance(lineage_payload["artifacts"], list)

        events_response = client.get(f"/runs/{run_id}/events", headers=auth_headers)
        assert events_response.status_code == 200
        events_payload = events_response.json()
        assert len(events_payload) >= 1
        assert events_payload[0]["event_type"] == "run_created"
        assert events_payload[0]["status"] == "queued"
        assert isinstance(events_payload[0]["metadata"], dict)
        assert events_payload[0]["dataset_version_id"] == version_id
        assert events_payload[0]["environment_profile_version_id"] == env_version_id
        assert events_payload[0]["training_template_id"] == template_id
        assert events_payload[0]["training_template_type"] == "sft"
        first_event_metadata = json.loads(events_payload[0]["metadata_json"])
        assert first_event_metadata["environment_profile_version_id"] == env_version_id
