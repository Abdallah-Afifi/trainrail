from sqlmodel import Session, delete

from fastapi.testclient import TestClient

from trainrail_api.db import engine, init_db
from trainrail_api.main import app
from trainrail_api.models.run import Run
from trainrail_api.models.run_event import RunEvent


def _reset_metrics_data() -> None:
    with Session(engine) as session:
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
        assert isinstance(payload["kpis"]["top_failure_categories"], list)
