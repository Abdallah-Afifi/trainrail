from sqlalchemy import text
from sqlmodel import Session, delete

from fastapi.testclient import TestClient

from trainrail_api.db import engine, init_db
from trainrail_api.models.artifact import Artifact
from trainrail_api.models.eval_job import EvalJob, EvalResult
from trainrail_api.models.environment_validation_record import EnvironmentValidationRecord
from trainrail_api.main import app
from trainrail_api.models.run import Run
from trainrail_api.models.run_dataset_link import RunDatasetLink
from trainrail_api.models.run_environment_link import RunEnvironmentLink
from trainrail_api.models.run_event import RunEvent
from trainrail_api.models.run_template_link import RunTemplateLink
from trainrail_api.models.training_template import TrainingTemplate


def _reset_metrics_data() -> None:
    with Session(engine) as session:
        session.exec(text("UPDATE run SET eval_job_id = NULL"))
        session.exec(delete(EvalResult))
        session.exec(delete(EvalJob))
        session.exec(delete(Artifact))
        session.exec(delete(EnvironmentValidationRecord))
        session.exec(delete(RunDatasetLink))
        session.exec(delete(RunEnvironmentLink))
        session.exec(delete(RunTemplateLink))
        session.exec(delete(TrainingTemplate))
        session.exec(delete(RunEvent))
        session.exec(delete(Run))
        session.commit()


def test_metrics_requires_api_key() -> None:
    with TestClient(app) as client:
        response = client.get("/metrics")
        assert response.status_code == 401
        body = response.json()
        assert body["error"] == "http_error"
        assert body["message"] == "Unauthorized"


def test_metrics_aggregates(auth_headers: dict[str, str]) -> None:
    init_db()
    _reset_metrics_data()

    with Session(engine) as session:
        session.add(
            TrainingTemplate(
                id="tmpl_sft",
                name="sft-default-v1",
                template_type="sft",
                spec_json='{"required_config_keys": ["epochs"]}',
            )
        )
        session.add(
            TrainingTemplate(
                id="tmpl_dpo",
                name="dpo-default-v1",
                template_type="dpo",
                spec_json='{"required_config_keys": ["epochs", "beta"]}',
            )
        )
        session.add(
            Run(
                id="run_succeeded",
                model_name="m1",
                dataset_uri="s3://d1",
                compute_target="aws",
                trainer="qlora-sft",
                config_json="{}",
                status="succeeded",
            )
        )
        session.add(
            Run(
                id="run_failed",
                model_name="m2",
                dataset_uri="s3://d2",
                compute_target="aws",
                trainer="qlora-sft",
                config_json="{}",
                status="failed",
                failure_category="oom",
                suggested_fix="reduce batch size",
            )
        )
        session.add(RunTemplateLink(run_id="run_succeeded", training_template_id="tmpl_sft"))
        session.add(RunTemplateLink(run_id="run_failed", training_template_id="tmpl_dpo"))
        session.add(RunDatasetLink(run_id="run_succeeded", dataset_version_id="dsv_valid"))
        session.add(RunEnvironmentLink(run_id="run_succeeded", environment_profile_version_id="epv_valid"))
        session.add(RunDatasetLink(run_id="run_failed", dataset_version_id="dsv_invalid"))
        session.add(Artifact(run_id="run_succeeded", kind="eval_summary", uri="s3://a/eval.json", metadata_json='{"summary": {"overall": 90}}'))
        session.add(Artifact(run_id="run_succeeded", kind="model", uri="s3://a/model", metadata_json="{}"))
        session.add(Artifact(run_id="run_failed", kind="failure_log", uri="s3://a/failure", metadata_json="{}"))
        session.add(
            RunEvent(
                run_id="run_failed",
                event_type="attempt_started",
                status="running",
                message="Attempt 1 started",
                metadata_json='{"attempt":1}',
            )
        )
        session.add(
            RunEvent(
                run_id="run_failed",
                event_type="retry_scheduled",
                status="queued",
                message="Retry scheduled",
                metadata_json='{"attempt":1,"next_attempt":2}',
            )
        )
        session.add(
            RunEnvironmentLink(
                run_id="run_failed",
                environment_profile_version_id="epv_valid",
            )
        )
        session.add(
            EnvironmentValidationRecord(
                environment_profile_version_id="epv_valid",
                result="pass",
                score=100,
                checks_json="[]",
                remediation_json="[]",
            )
        )
        session.add(
            EnvironmentValidationRecord(
                environment_profile_version_id="epv_invalid",
                result="fail",
                score=50,
                checks_json="[]",
                remediation_json='["upgrade cuda"]',
            )
        )
        session.commit()

    with TestClient(app) as client:
        response = client.get("/metrics?days=7", headers=auth_headers)
        assert response.status_code == 200
        payload = response.json()

        assert payload["window_days"] == 7
        assert payload["total_runs"] == 2
        assert payload["runs_by_status"]["succeeded"] == 1
        assert payload["runs_by_status"]["failed"] == 1
        assert payload["failures_by_category"]["oom"] == 1
        assert payload["retry_metrics"]["scheduled_retries"] == 1
        assert payload["retry_metrics"]["attempts_started"] == 1
        assert payload["kpis"]["run_success_rate"] == 0.5
        assert payload["kpis"]["retry_rate"] == 0.5
        assert payload["kpis"]["validated_environment_profile_adoption_rate"] == 1.0
        assert payload["kpis"]["successful_runs_with_eval_summary_rate"] == 1.0
        assert payload["kpis"]["reproducibility_audit_pass_rate"] == 1.0
        assert payload["kpis"]["mttd_reduction_rate"] is None
        assert payload["track_c_alignment"]["eval_summary_coverage_target_met"] is True
        assert payload["track_c_alignment"]["reproducibility_audit_target_met"] is True
        assert payload["track_c_alignment"]["diagnosis_reduction_target_met"] is False
        assert payload["environment_metrics"]["runs_with_environment_profile"] == 2
        assert payload["environment_metrics"]["runs_with_validated_environment_profile"] == 2
        assert payload["environment_metrics"]["failed_environment_validations"] == 1
        assert payload["template_metrics"]["runs_by_template_type"]["sft"] == 1
        assert payload["template_metrics"]["runs_by_template_type"]["dpo"] == 1
        assert payload["template_metrics"]["reliability_by_template_type"]["sft"]["run_success_rate"] == 1.0
        assert payload["template_metrics"]["reliability_by_template_type"]["dpo"]["run_success_rate"] == 0.0
        assert payload["template_metrics"]["failures_by_template_type"]["dpo"]["oom"] == 1
        assert isinstance(payload["kpis"]["top_failure_categories"], list)
