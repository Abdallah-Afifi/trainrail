from fastapi.testclient import TestClient

from trainrail_api.main import app


def test_template_create_list_get_and_contract_validation(auth_headers: dict[str, str]) -> None:
    with TestClient(app) as client:
        create_response = client.post(
            "/templates",
            json={
                "name": "dpo-default-v1",
                "template_type": "dpo",
                "required_config_keys": ["epochs", "beta"],
                "allowed_trainers": ["dpo"],
                "description": "DPO baseline template",
            },
            headers=auth_headers,
        )
        assert create_response.status_code == 200
        payload = create_response.json()
        template_id = payload["training_template_id"]

        list_response = client.get("/templates", headers=auth_headers)
        assert list_response.status_code == 200
        assert any(item["training_template_id"] == template_id for item in list_response.json())

        get_response = client.get(f"/templates/{template_id}", headers=auth_headers)
        assert get_response.status_code == 200
        assert get_response.json()["template_type"] == "dpo"

        validate_pass = client.post(
            f"/templates/{template_id}/validate-run-contract",
            json={"trainer": "dpo", "config": {"epochs": 1, "beta": 0.1}},
            headers=auth_headers,
        )
        assert validate_pass.status_code == 200
        pass_payload = validate_pass.json()
        assert pass_payload["result"] == "pass"
        assert pass_payload["missing_config_keys"] == []
        assert pass_payload["trainer_allowed"] is True

        validate_fail = client.post(
            f"/templates/{template_id}/validate-run-contract",
            json={"trainer": "qlora-sft", "config": {"epochs": 1}},
            headers=auth_headers,
        )
        assert validate_fail.status_code == 200
        fail_payload = validate_fail.json()
        assert fail_payload["result"] == "fail"
        assert "beta" in fail_payload["missing_config_keys"]
        assert fail_payload["trainer_allowed"] is False
        assert len(fail_payload["remediation"]) >= 1


def test_template_not_found_paths(auth_headers: dict[str, str]) -> None:
    with TestClient(app) as client:
        get_response = client.get("/templates/tmpl_missing", headers=auth_headers)
        assert get_response.status_code == 404
        assert get_response.json()["message"] == "Training template not found"

        validate_response = client.post(
            "/templates/tmpl_missing/validate-run-contract",
            json={"trainer": "dpo", "config": {}},
            headers=auth_headers,
        )
        assert validate_response.status_code == 404
        assert validate_response.json()["message"] == "Training template not found"
