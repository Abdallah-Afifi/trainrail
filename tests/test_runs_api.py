import json

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from trainrail_api.db import engine
from trainrail_api.main import app
from trainrail_api.models.run import Run
from trainrail_api.models.run_event import RunEvent
from trainrail_worker.jobs.run_worker import process_run_by_id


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


def test_compare_and_clone_run_endpoints(auth_headers: dict[str, str]) -> None:
    with TestClient(app) as client:
        dataset_response = client.post(
            "/datasets",
            json={"name": "compare-clone-dataset", "description": "Compare clone dataset"},
            headers=auth_headers,
        )
        assert dataset_response.status_code == 200
        dataset_id = dataset_response.json()["dataset_id"]

        version_response = client.post(
            f"/datasets/{dataset_id}/versions",
            json={
                "source_uri": "s3://datasets/compare-clone-v1",
                "schema_definition": {"columns": ["instruction", "output"]},
                "row_count": 1200,
            },
            headers=auth_headers,
        )
        assert version_response.status_code == 200
        version_id = version_response.json()["dataset_version_id"]

        env_profile_response = client.post(
            "/environments/profiles",
            json={"name": "compare-clone-profile", "description": "Compare clone profile"},
            headers=auth_headers,
        )
        assert env_profile_response.status_code == 200
        env_profile_id = env_profile_response.json()["environment_profile_id"]

        env_version_response = client.post(
            f"/environments/profiles/{env_profile_id}/versions",
            json={
                "version_label": "v1",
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
                "installed_packages": {"torch": "2.2.2", "transformers": "4.40.2"},
            },
            headers=auth_headers,
        )
        assert env_validate_response.status_code == 200
        assert env_validate_response.json()["result"] == "pass"

        template_response = client.post(
            "/templates",
            json={
                "name": "clone-template",
                "template_type": "sft",
                "required_config_keys": ["epochs", "lr"],
                "allowed_trainers": ["qlora-sft"],
                "description": "Template for clone/compare",
            },
            headers=auth_headers,
        )
        assert template_response.status_code == 200
        template_id = template_response.json()["training_template_id"]

        run_1_response = client.post(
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
        assert run_1_response.status_code == 200
        run_1_id = run_1_response.json()["run_id"]

        run_2_response = client.post(
            "/runs",
            json={
                "model_name": "meta-llama/Llama-3-8B",
                "dataset_version_id": version_id,
                "compute_target": "aws-us-west-2",
                "trainer": "qlora-sft",
                "config": {"lr": 2e-4, "epochs": 1},
                "environment_profile_version_id": env_version_id,
                "training_template_id": template_id,
            },
            headers=auth_headers,
        )
        assert run_2_response.status_code == 200
        run_2_id = run_2_response.json()["run_id"]

        compare_response = client.get(f"/runs/compare?ids={run_1_id},{run_2_id}", headers=auth_headers)
        assert compare_response.status_code == 200
        compare_payload = compare_response.json()
        assert len(compare_payload["runs"]) == 2
        assert "compute_target" in compare_payload["differing_fields"]
        assert "config" in compare_payload["differing_fields"]
        compute_target_diff = next(
            item for item in compare_payload["field_diffs"] if item["field"] == "compute_target"
        )
        diff_values = {entry["run_id"]: entry["value"] for entry in compute_target_diff["values"]}
        assert diff_values[run_1_id] == "aws-us-east-1"
        assert diff_values[run_2_id] == "aws-us-west-2"

        clone_response = client.post(
            f"/runs/{run_1_id}/clone",
            json={"compute_target": "aws-eu-central-1", "config_overrides": {"epochs": 2}},
            headers=auth_headers,
        )
        assert clone_response.status_code == 200
        clone_payload = clone_response.json()
        assert clone_payload["source_run_id"] == run_1_id

        cloned_run_response = client.get(f"/runs/{clone_payload['run_id']}", headers=auth_headers)
        assert cloned_run_response.status_code == 200
        assert cloned_run_response.json()["status"] == "queued"


def test_diagnose_run_endpoint_returns_failure_details(auth_headers: dict[str, str]) -> None:
    with TestClient(app) as client:
        dataset_response = client.post(
            "/datasets",
            json={"name": "diagnose-dataset", "description": "Failure diagnosis dataset"},
            headers=auth_headers,
        )
        assert dataset_response.status_code == 200
        dataset_id = dataset_response.json()["dataset_id"]

        version_response = client.post(
            f"/datasets/{dataset_id}/versions",
            json={
                "source_uri": "s3://datasets/diagnose-v1",
                "schema_definition": {"columns": ["instruction", "output"]},
                "row_count": 800,
            },
            headers=auth_headers,
        )
        assert version_response.status_code == 200
        version_id = version_response.json()["dataset_version_id"]

        env_profile_response = client.post(
            "/environments/profiles",
            json={"name": "diagnose-profile", "description": "Failure diagnosis profile"},
            headers=auth_headers,
        )
        assert env_profile_response.status_code == 200
        env_profile_id = env_profile_response.json()["environment_profile_id"]

        env_version_response = client.post(
            f"/environments/profiles/{env_profile_id}/versions",
            json={
                "version_label": "v1",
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
                "installed_packages": {"torch": "2.2.2", "transformers": "4.40.2"},
            },
            headers=auth_headers,
        )
        assert env_validate_response.status_code == 200

        create_response = client.post(
            "/runs",
            json={
                "model_name": "meta-llama/Llama-3-8B",
                "dataset_version_id": version_id,
                "compute_target": "aws-us-east-1",
                "trainer": "qlora-sft",
                "config": {"force_fail": True, "max_attempts": 1},
                "environment_profile_version_id": env_version_id,
            },
            headers=auth_headers,
        )
        assert create_response.status_code == 200
        run_id = create_response.json()["run_id"]

    with Session(engine) as session:
        run = session.exec(select(Run).where(Run.id == run_id)).first()
        assert run is not None
        run.status = "queued"
        session.add(run)
        session.commit()
        processed = process_run_by_id(session, run_id)
        assert processed is True
        failed_event = (
            session.exec(
                select(RunEvent)
                .where(RunEvent.run_id == run_id)
                .where(RunEvent.event_type == "run_failed")
            ).first()
        )
        assert failed_event is not None

    with TestClient(app) as client:
        diagnose_response = client.get(f"/runs/{run_id}/diagnose", headers=auth_headers)
        assert diagnose_response.status_code == 200
        diagnose_payload = diagnose_response.json()
        assert diagnose_payload["run_id"] == run_id
        assert diagnose_payload["status"] == "failed"
        assert diagnose_payload["failure_category"]
        assert diagnose_payload["suggested_fix"]
        assert isinstance(diagnose_payload["confidence"], float)
        assert diagnose_payload["source_snippet"]
        assert diagnose_payload["latest_failure_event_type"] == "run_failed"
        assert isinstance(diagnose_payload["ranked_fix_suggestions"], list)
        assert diagnose_payload["ranked_fix_suggestions"]
        first_suggestion = diagnose_payload["ranked_fix_suggestions"][0]
        assert "category" in first_suggestion
        assert "remediation" in first_suggestion
        assert "confidence" in first_suggestion


def test_promote_run_endpoint_success(auth_headers: dict[str, str]) -> None:
    with TestClient(app) as client:
        dataset_response = client.post(
            "/datasets",
            json={"name": "promote-dataset", "description": "Promotion pass dataset"},
            headers=auth_headers,
        )
        assert dataset_response.status_code == 200
        dataset_id = dataset_response.json()["dataset_id"]

        version_response = client.post(
            f"/datasets/{dataset_id}/versions",
            json={
                "source_uri": "s3://datasets/promote-pass-v1",
                "schema_definition": {"columns": ["instruction", "output"]},
                "row_count": 1000,
            },
            headers=auth_headers,
        )
        assert version_response.status_code == 200
        version_id = version_response.json()["dataset_version_id"]

        env_profile_response = client.post(
            "/environments/profiles",
            json={"name": "promote-profile", "description": "Promotion profile"},
            headers=auth_headers,
        )
        assert env_profile_response.status_code == 200
        env_profile_id = env_profile_response.json()["environment_profile_id"]

        env_version_response = client.post(
            f"/environments/profiles/{env_profile_id}/versions",
            json={
                "version_label": "v1",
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
                "installed_packages": {"torch": "2.2.2", "transformers": "4.40.2"},
            },
            headers=auth_headers,
        )
        assert env_validate_response.status_code == 200

        create_response = client.post(
            "/runs",
            json={
                "model_name": "meta-llama/Llama-3-8B",
                "dataset_version_id": version_id,
                "compute_target": "aws-us-east-1",
                "trainer": "qlora-sft",
                "config": {
                    "eval_quality_score": 90,
                    "eval_safety_score": 92,
                    "eval_regression_score": 88,
                },
                "environment_profile_version_id": env_version_id,
            },
            headers=auth_headers,
        )
        assert create_response.status_code == 200
        run_id = create_response.json()["run_id"]

    with Session(engine) as session:
        processed = process_run_by_id(session, run_id)
        assert processed is True

    with TestClient(app) as client:
        promote_response = client.post(f"/runs/{run_id}/promote", headers=auth_headers)
        assert promote_response.status_code == 200
        payload = promote_response.json()
        assert payload["run_id"] == run_id
        assert payload["promoted"] is True
        assert payload["reason"] == "Run promoted"

        status_response = client.get(f"/runs/{run_id}", headers=auth_headers)
        assert status_response.status_code == 200
        status_payload = status_response.json()
        assert status_payload["promotion_decision"] == "promoted"
        assert status_payload["promotion_reason"] == "Run promoted"
        assert status_payload["promotion_recorded_at"]


def test_promote_run_endpoint_blocked_on_low_scores(auth_headers: dict[str, str]) -> None:
    with TestClient(app) as client:
        dataset_response = client.post(
            "/datasets",
            json={"name": "promote-block-dataset", "description": "Promotion blocked dataset"},
            headers=auth_headers,
        )
        assert dataset_response.status_code == 200
        dataset_id = dataset_response.json()["dataset_id"]

        version_response = client.post(
            f"/datasets/{dataset_id}/versions",
            json={
                "source_uri": "s3://datasets/promote-block-v1",
                "schema_definition": {"columns": ["instruction", "output"]},
                "row_count": 900,
            },
            headers=auth_headers,
        )
        assert version_response.status_code == 200
        version_id = version_response.json()["dataset_version_id"]

        env_profile_response = client.post(
            "/environments/profiles",
            json={"name": "promote-block-profile", "description": "Promotion block profile"},
            headers=auth_headers,
        )
        assert env_profile_response.status_code == 200
        env_profile_id = env_profile_response.json()["environment_profile_id"]

        env_version_response = client.post(
            f"/environments/profiles/{env_profile_id}/versions",
            json={
                "version_label": "v1",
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
                "installed_packages": {"torch": "2.2.2", "transformers": "4.40.2"},
            },
            headers=auth_headers,
        )
        assert env_validate_response.status_code == 200

        create_response = client.post(
            "/runs",
            json={
                "model_name": "meta-llama/Llama-3-8B",
                "dataset_version_id": version_id,
                "compute_target": "aws-us-east-1",
                "trainer": "qlora-sft",
                "config": {
                    "eval_quality_score": 62,
                    "eval_safety_score": 65,
                    "eval_regression_score": 60,
                },
                "environment_profile_version_id": env_version_id,
            },
            headers=auth_headers,
        )
        assert create_response.status_code == 200
        run_id = create_response.json()["run_id"]

    with Session(engine) as session:
        processed = process_run_by_id(session, run_id)
        assert processed is True

    with TestClient(app) as client:
        promote_response = client.post(f"/runs/{run_id}/promote", headers=auth_headers)
        assert promote_response.status_code == 200
        payload = promote_response.json()
        assert payload["run_id"] == run_id
        assert payload["promoted"] is False
        assert "below threshold" in payload["reason"]

        status_response = client.get(f"/runs/{run_id}", headers=auth_headers)
        assert status_response.status_code == 200
        status_payload = status_response.json()
        assert status_payload["promotion_decision"] == "blocked"
        assert "below threshold" in status_payload["promotion_reason"]
        assert status_payload["promotion_recorded_at"]
