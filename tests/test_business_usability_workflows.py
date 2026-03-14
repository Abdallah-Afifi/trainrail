from fastapi.testclient import TestClient
from sqlmodel import Session, select

from trainrail_api.db import engine
from trainrail_api.main import app
from trainrail_api.models.run import Run
from trainrail_worker.jobs.run_worker import process_run_by_id


def _create_dataset_version(client: TestClient, auth_headers: dict[str, str], row_count: int = 12000) -> str:
    dataset_response = client.post(
        "/datasets",
        json={"name": "track-d-dataset", "description": "Track D dataset"},
        headers=auth_headers,
    )
    assert dataset_response.status_code == 200
    dataset_id = dataset_response.json()["dataset_id"]

    version_response = client.post(
        f"/datasets/{dataset_id}/versions",
        json={
            "source_uri": "s3://datasets/track-d/train.parquet",
            "schema_definition": {"columns": ["prompt", "response"]},
            "row_count": row_count,
        },
        headers=auth_headers,
    )
    assert version_response.status_code == 200
    return version_response.json()["dataset_version_id"]


def _create_validated_environment_profile(client: TestClient, auth_headers: dict[str, str]) -> str:
    profile_response = client.post(
        "/environments/profiles",
        json={"name": "track-d-env", "description": "Track D env"},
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
            "installed_packages": {"torch": "2.2.2", "transformers": "4.40.2"},
        },
        headers=auth_headers,
    )
    assert validate_response.status_code == 200
    assert validate_response.json()["result"] == "pass"

    return version_id


def _create_template(client: TestClient, auth_headers: dict[str, str], template_type: str = "sft") -> str:
    template_response = client.post(
        "/templates",
        json={
            "name": "track-d-template",
            "template_type": template_type,
            "required_config_keys": ["epochs", "lr"],
            "allowed_trainers": ["qlora-sft"] if template_type == "sft" else ["dpo"],
            "description": "Track D template",
        },
        headers=auth_headers,
    )
    assert template_response.status_code == 200
    return template_response.json()["training_template_id"]


def _set_relaxed_default_budget_policy(client: TestClient, auth_headers: dict[str, str]) -> None:
    response = client.post(
        "/runs/budget-policy",
        json={
            "org_id": "default",
            "max_cost_usd": 1000.0,
            "max_duration_minutes": 5000,
            "enforcement_mode": "warn",
        },
        headers=auth_headers,
    )
    assert response.status_code == 200


def test_cost_estimate_and_guardrail_policy(auth_headers: dict[str, str]) -> None:
    with TestClient(app) as client:
        dataset_version_id = _create_dataset_version(client, auth_headers, row_count=200000)
        env_version_id = _create_validated_environment_profile(client, auth_headers)
        org_id = "finance-team"

        policy_response = client.post(
            "/runs/budget-policy",
            json={
                "org_id": org_id,
                "max_cost_usd": 1.0,
                "max_duration_minutes": 10,
                "enforcement_mode": "block",
            },
            headers=auth_headers,
        )
        assert policy_response.status_code == 200

        estimate_response = client.post(
            "/runs/estimate",
            json={
                "model_name": "meta-llama/Llama-3-70B",
                "dataset_version_id": dataset_version_id,
                "template_type": "dpo",
                "trainer": "dpo",
                "environment_profile_version_id": env_version_id,
                "compute_target": "cluster-prod",
                "org_id": org_id,
            },
            headers=auth_headers,
        )
        assert estimate_response.status_code == 200
        estimate_payload = estimate_response.json()
        assert estimate_payload["estimated_cost_usd"] > 0
        assert estimate_payload["estimated_minutes"] > 0

        guardrail_response = client.post(
            "/runs/guardrail-check",
            json={
                "estimate_request": {
                    "model_name": "meta-llama/Llama-3-70B",
                    "dataset_version_id": dataset_version_id,
                    "template_type": "dpo",
                    "trainer": "dpo",
                    "environment_profile_version_id": env_version_id,
                    "compute_target": "cluster-prod",
                    "org_id": org_id,
                }
            },
            headers=auth_headers,
        )
        assert guardrail_response.status_code == 200
        guardrail_payload = guardrail_response.json()
        assert guardrail_payload["result"] == "block"
        assert len(guardrail_payload["reasons"]) >= 1


def test_approval_gate_annotations_and_decision_log(auth_headers: dict[str, str]) -> None:
    with TestClient(app) as client:
        _set_relaxed_default_budget_policy(client, auth_headers)
        dataset_version_id = _create_dataset_version(client, auth_headers, row_count=4000)
        env_version_id = _create_validated_environment_profile(client, auth_headers)
        template_id = _create_template(client, auth_headers)

        create_run_response = client.post(
            "/runs",
            json={
                "model_name": "meta-llama/Llama-3-8B",
                "dataset_version_id": dataset_version_id,
                "compute_target": "aws-us-east-1",
                "trainer": "qlora-sft",
                "config": {"lr": 1e-4, "epochs": 1},
                "environment_profile_version_id": env_version_id,
                "training_template_id": template_id,
            },
            headers=auth_headers,
        )
        assert create_run_response.status_code == 200
        run_id = create_run_response.json()["run_id"]

        gate_response = client.post(
            f"/runs/{run_id}/approval-gate",
            json={"required_roles": ["approver"], "actor_role": "admin", "notes": "Needs approval"},
            headers=auth_headers,
        )
        assert gate_response.status_code == 200
        assert gate_response.json()["status"] == "pending"

        reject_role_response = client.post(
            f"/runs/{run_id}/approval-decision",
            json={"decision": "approved", "actor_role": "viewer", "comment": "trying approve"},
            headers=auth_headers,
        )
        assert reject_role_response.status_code == 400

        approve_response = client.post(
            f"/runs/{run_id}/approval-decision",
            json={"decision": "approved", "actor_role": "approver", "comment": "approved for run"},
            headers=auth_headers,
        )
        assert approve_response.status_code == 200
        assert approve_response.json()["status"] == "approved"

        annotation_response = client.post(
            f"/runs/{run_id}/annotations",
            json={"message": "Run approved after review", "author_role": "approver"},
            headers=auth_headers,
        )
        assert annotation_response.status_code == 200

        annotations_response = client.get(f"/runs/{run_id}/annotations", headers=auth_headers)
        assert annotations_response.status_code == 200
        assert len(annotations_response.json()) >= 1

        decision_log_response = client.get(f"/runs/{run_id}/decision-log", headers=auth_headers)
        assert decision_log_response.status_code == 200
        actions = {item["action"] for item in decision_log_response.json()}
        assert "approval_gate_set" in actions
        assert "approved" in actions
        assert "annotate" in actions

        with Session(engine) as session:
            assert process_run_by_id(session, run_id) is True


def test_stop_loss_and_promotion_state_endpoints(auth_headers: dict[str, str]) -> None:
    with TestClient(app) as client:
        _set_relaxed_default_budget_policy(client, auth_headers)
        dataset_version_id = _create_dataset_version(client, auth_headers, row_count=3000)
        env_version_id = _create_validated_environment_profile(client, auth_headers)
        template_id = _create_template(client, auth_headers)

        create_run_response = client.post(
            "/runs",
            json={
                "model_name": "meta-llama/Llama-3-8B",
                "dataset_version_id": dataset_version_id,
                "compute_target": "aws-us-east-1",
                "trainer": "qlora-sft",
                "config": {"lr": 1e-4, "epochs": 1},
                "environment_profile_version_id": env_version_id,
                "training_template_id": template_id,
            },
            headers=auth_headers,
        )
        assert create_run_response.status_code == 200
        run_id = create_run_response.json()["run_id"]

        stop_loss_response = client.post(
            f"/runs/{run_id}/stop-loss",
            json={"reason": "manual stop requested", "threshold_exceeded": "manual", "actor_role": "admin"},
            headers=auth_headers,
        )
        assert stop_loss_response.status_code == 200
        assert stop_loss_response.json()["stopped"] is True

        with Session(engine) as session:
            run = session.exec(select(Run).where(Run.id == run_id)).first()
            assert run is not None
            assert run.status == "failed"
            assert run.failure_category == "stop_loss"

        template_state_response = client.post(
            f"/templates/{template_id}/promotion-state",
            json={"state": "approved", "actor_role": "admin", "notes": "Ready for shared use"},
            headers=auth_headers,
        )
        assert template_state_response.status_code == 200
        assert template_state_response.json()["promotion_state"] == "approved"

        profile_list = client.get("/environments/profiles", headers=auth_headers)
        assert profile_list.status_code == 200
        profile_id = profile_list.json()[0]["environment_profile_id"]

        profile_state_response = client.post(
            f"/environments/profiles/{profile_id}/promotion-state",
            json={"state": "approved", "actor_role": "admin", "notes": "Validated for team usage"},
            headers=auth_headers,
        )
        assert profile_state_response.status_code == 200
        assert profile_state_response.json()["promotion_state"] == "approved"


def test_guardrail_warn_mode_and_cheaper_equivalents(auth_headers: dict[str, str]) -> None:
    with TestClient(app) as client:
        dataset_version_id = _create_dataset_version(client, auth_headers, row_count=60000)
        env_version_id = _create_validated_environment_profile(client, auth_headers)

        policy_response = client.post(
            "/runs/budget-policy",
            json={
                "org_id": "default",
                "max_cost_usd": 0.5,
                "max_duration_minutes": 5,
                "enforcement_mode": "warn",
            },
            headers=auth_headers,
        )
        assert policy_response.status_code == 200

        guardrail_response = client.post(
            "/runs/guardrail-check",
            json={
                "estimate_request": {
                    "model_name": "meta-llama/Llama-3-34B",
                    "dataset_version_id": dataset_version_id,
                    "template_type": "dpo",
                    "trainer": "full-finetune",
                    "environment_profile_version_id": env_version_id,
                    "compute_target": "cluster-prod",
                    "org_id": "default",
                }
            },
            headers=auth_headers,
        )
        assert guardrail_response.status_code == 200
        payload = guardrail_response.json()
        assert payload["result"] == "warn"
        assert payload["estimate"]["estimated_cost_usd"] > 0
        assert len(payload["estimate"]["cheaper_equivalents"]) >= 1


def test_explicit_approve_reject_endpoints(auth_headers: dict[str, str]) -> None:
    with TestClient(app) as client:
        _set_relaxed_default_budget_policy(client, auth_headers)
        dataset_version_id = _create_dataset_version(client, auth_headers, row_count=5000)
        env_version_id = _create_validated_environment_profile(client, auth_headers)
        template_id = _create_template(client, auth_headers)

        run_response = client.post(
            "/runs",
            json={
                "model_name": "meta-llama/Llama-3-8B",
                "dataset_version_id": dataset_version_id,
                "compute_target": "aws-us-east-1",
                "trainer": "qlora-sft",
                "config": {"lr": 1e-4, "epochs": 1},
                "environment_profile_version_id": env_version_id,
                "training_template_id": template_id,
            },
            headers=auth_headers,
        )
        assert run_response.status_code == 200
        run_id = run_response.json()["run_id"]

        gate_response = client.post(
            f"/runs/{run_id}/approval-gate",
            json={"required_roles": ["approver"], "actor_role": "admin", "notes": "approval required"},
            headers=auth_headers,
        )
        assert gate_response.status_code == 200

        reject_response = client.post(
            f"/runs/{run_id}/reject",
            json={"actor_role": "approver", "comment": "rejected"},
            headers=auth_headers,
        )
        assert reject_response.status_code == 200
        assert reject_response.json()["status"] == "rejected"

        # Create another run to validate the explicit approve alias.
        second_run_response = client.post(
            "/runs",
            json={
                "model_name": "meta-llama/Llama-3-8B",
                "dataset_version_id": dataset_version_id,
                "compute_target": "aws-us-east-1",
                "trainer": "qlora-sft",
                "config": {"lr": 1e-4, "epochs": 1},
                "environment_profile_version_id": env_version_id,
                "training_template_id": template_id,
            },
            headers=auth_headers,
        )
        assert second_run_response.status_code == 200
        second_run_id = second_run_response.json()["run_id"]

        second_gate_response = client.post(
            f"/runs/{second_run_id}/approval-gate",
            json={"required_roles": ["approver"], "actor_role": "admin", "notes": "approval required"},
            headers=auth_headers,
        )
        assert second_gate_response.status_code == 200

        approve_response = client.post(
            f"/runs/{second_run_id}/approve",
            json={"actor_role": "approver", "comment": "approved"},
            headers=auth_headers,
        )
        assert approve_response.status_code == 200
        assert approve_response.json()["status"] == "approved"


def test_template_promote_deprecate_permissions(auth_headers: dict[str, str]) -> None:
    with TestClient(app) as client:
        template_id = _create_template(client, auth_headers, template_type="dpo")

        forbidden_promote = client.post(
            f"/templates/{template_id}/promote",
            json={"actor_role": "viewer", "notes": "try promote"},
            headers=auth_headers,
        )
        assert forbidden_promote.status_code == 403

        promote = client.post(
            f"/templates/{template_id}/promote",
            json={"actor_role": "approver", "notes": "approved for team"},
            headers=auth_headers,
        )
        assert promote.status_code == 200
        assert promote.json()["promotion_state"] == "approved"

        forbidden_deprecate = client.post(
            f"/templates/{template_id}/deprecate",
            json={"actor_role": "approver", "notes": "try deprecate"},
            headers=auth_headers,
        )
        assert forbidden_deprecate.status_code == 403

        deprecate = client.post(
            f"/templates/{template_id}/deprecate",
            json={"actor_role": "admin", "notes": "retire old template"},
            headers=auth_headers,
        )
        assert deprecate.status_code == 200
        assert deprecate.json()["promotion_state"] == "deprecated"


def test_workspace_crud_and_role_validation(auth_headers: dict[str, str]) -> None:
    with TestClient(app) as client:
        invalid_workspace = client.post(
            "/workspaces",
            json={
                "org_id": "platform",
                "name": "invalid-workspace",
                "members": [{"user_id": "u1", "role": "owner"}],
            },
            headers=auth_headers,
        )
        assert invalid_workspace.status_code == 400

        create_workspace = client.post(
            "/workspaces",
            json={
                "org_id": "platform",
                "name": "ml-team-workspace",
                "members": [
                    {"user_id": "u-admin", "role": "admin"},
                    {"user_id": "u-approver", "role": "approver"},
                ],
            },
            headers=auth_headers,
        )
        assert create_workspace.status_code == 200
        workspace_id = create_workspace.json()["workspace_id"]

        list_workspace = client.get("/workspaces?org_id=platform", headers=auth_headers)
        assert list_workspace.status_code == 200
        assert any(item["workspace_id"] == workspace_id for item in list_workspace.json())

        get_workspace = client.get(f"/workspaces/{workspace_id}", headers=auth_headers)
        assert get_workspace.status_code == 200
        payload = get_workspace.json()
        assert payload["name"] == "ml-team-workspace"
        assert len(payload["members"]) == 2


def test_worker_respects_approval_gate_until_approved(auth_headers: dict[str, str]) -> None:
    with TestClient(app) as client:
        _set_relaxed_default_budget_policy(client, auth_headers)
        dataset_version_id = _create_dataset_version(client, auth_headers, row_count=3500)
        env_version_id = _create_validated_environment_profile(client, auth_headers)
        template_id = _create_template(client, auth_headers)

        create_run_response = client.post(
            "/runs",
            json={
                "model_name": "meta-llama/Llama-3-8B",
                "dataset_version_id": dataset_version_id,
                "compute_target": "aws-us-east-1",
                "trainer": "qlora-sft",
                "config": {"lr": 1e-4, "epochs": 1},
                "environment_profile_version_id": env_version_id,
                "training_template_id": template_id,
            },
            headers=auth_headers,
        )
        assert create_run_response.status_code == 200
        run_id = create_run_response.json()["run_id"]

        gate_response = client.post(
            f"/runs/{run_id}/approval-gate",
            json={"required_roles": ["approver"], "actor_role": "admin", "notes": "Needs explicit approval"},
            headers=auth_headers,
        )
        assert gate_response.status_code == 200
        assert gate_response.json()["status"] == "pending"

        with Session(engine) as session:
            # Should not execute while gate is pending.
            assert process_run_by_id(session, run_id) is False
            run = session.exec(select(Run).where(Run.id == run_id)).first()
            assert run is not None
            assert run.status == "queued"

        approve_response = client.post(
            f"/runs/{run_id}/approval-decision",
            json={"decision": "approved", "actor_role": "approver", "comment": "approved"},
            headers=auth_headers,
        )
        assert approve_response.status_code == 200
        assert approve_response.json()["status"] == "approved"

        with Session(engine) as session:
            assert process_run_by_id(session, run_id) is True


def test_run_creation_blocked_by_budget_policy(auth_headers: dict[str, str]) -> None:
    with TestClient(app) as client:
        dataset_version_id = _create_dataset_version(client, auth_headers, row_count=120000)
        env_version_id = _create_validated_environment_profile(client, auth_headers)
        template_id = _create_template(client, auth_headers, template_type="dpo")

        policy_response = client.post(
            "/runs/budget-policy",
            json={
                "org_id": "default",
                "max_cost_usd": 0.2,
                "max_duration_minutes": 2,
                "enforcement_mode": "block",
            },
            headers=auth_headers,
        )
        assert policy_response.status_code == 200

        create_run_response = client.post(
            "/runs",
            json={
                "model_name": "meta-llama/Llama-3-70B",
                "dataset_version_id": dataset_version_id,
                "compute_target": "cluster-prod",
                "trainer": "dpo",
                "config": {
                    "epochs": 1,
                    "lr": 1e-4,
                    "beta": 0.1,
                    "reference_model": "meta-llama/Llama-3-70B",
                },
                "environment_profile_version_id": env_version_id,
                "training_template_id": template_id,
            },
            headers=auth_headers,
        )
        assert create_run_response.status_code == 400
        assert "budget guardrails" in create_run_response.json()["message"].lower()

        # Reset default policy so other tests are not affected by this strict policy.
        _set_relaxed_default_budget_policy(client, auth_headers)


def test_run_promotion_readiness_endpoint(auth_headers: dict[str, str]) -> None:
    with TestClient(app) as client:
        _set_relaxed_default_budget_policy(client, auth_headers)
        dataset_version_id = _create_dataset_version(client, auth_headers, row_count=5000)
        env_version_id = _create_validated_environment_profile(client, auth_headers)
        template_id = _create_template(client, auth_headers)

        run_response = client.post(
            "/runs",
            json={
                "model_name": "meta-llama/Llama-3-8B",
                "dataset_version_id": dataset_version_id,
                "compute_target": "aws-us-east-1",
                "trainer": "qlora-sft",
                "config": {"lr": 1e-4, "epochs": 1},
                "environment_profile_version_id": env_version_id,
                "training_template_id": template_id,
            },
            headers=auth_headers,
        )
        assert run_response.status_code == 200
        run_id = run_response.json()["run_id"]

        gate_response = client.post(
            f"/runs/{run_id}/approval-gate",
            json={"required_roles": ["approver"], "actor_role": "admin", "notes": "approval required"},
            headers=auth_headers,
        )
        assert gate_response.status_code == 200

        approve_response = client.post(
            f"/runs/{run_id}/approve",
            json={"actor_role": "approver", "comment": "approved"},
            headers=auth_headers,
        )
        assert approve_response.status_code == 200

        with Session(engine) as session:
            assert process_run_by_id(session, run_id) is True

        eval_create = client.post(
            "/eval-jobs",
            json={
                "run_id": run_id,
                "eval_template_type": "default",
                "eval_config": {"max_samples": 20},
                "threshold_config": {"accuracy": 0.5},
            },
            headers=auth_headers,
        )
        assert eval_create.status_code == 200
        eval_job_id = eval_create.json()["id"]

        eval_update = client.patch(
            f"/eval-jobs/{eval_job_id}",
            json={"status": "succeeded", "results": {"accuracy": 0.72}},
            headers=auth_headers,
        )
        assert eval_update.status_code == 200

        threshold_check = client.post(
            f"/eval-jobs/{eval_job_id}/check-thresholds",
            headers=auth_headers,
        )
        assert threshold_check.status_code == 200
        assert threshold_check.json()["thresholds_met"] is True

        readiness = client.get(f"/runs/{run_id}/promotion-readiness", headers=auth_headers)
        assert readiness.status_code == 200
        payload = readiness.json()
        assert payload["run_id"] == run_id
        assert isinstance(payload["checks"], dict)
        assert "all_gates_passed" in payload["checks"]
