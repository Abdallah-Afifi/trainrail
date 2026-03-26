import json

from sqlmodel import Session, delete, select

from trainrail_api.db import engine, init_db
from trainrail_api.models.artifact import Artifact
from trainrail_api.models.run import Run
from trainrail_api.models.run_event import RunEvent
from trainrail_worker.jobs.run_worker import process_next_queued_run


def _reset_runs() -> None:
    with Session(engine) as session:
        session.exec(delete(Artifact))
        session.exec(delete(RunEvent))
        session.exec(delete(Run))
        session.commit()


def test_process_queued_run_success() -> None:
    init_db()
    _reset_runs()
    with Session(engine) as session:
        run = Run(
            id="run_success",
            model_name="model",
            dataset_uri="s3://dataset",
            compute_target="aws",
            trainer="qlora-sft",
            config_json='{"epochs": 1}',
            status="queued",
        )
        session.add(run)
        session.commit()

    with Session(engine) as session:
        processed = process_next_queued_run(session)
        assert processed is True

    with Session(engine) as session:
        saved = session.exec(select(Run).where(Run.id == "run_success")).first()
        assert saved is not None
        assert saved.status == "succeeded"
        artifacts = list(session.exec(select(Artifact).where(Artifact.run_id == "run_success")))
        kinds = {artifact.kind for artifact in artifacts}
        assert "checkpoint" in kinds
        assert "model" in kinds
        events = list(session.exec(select(RunEvent).where(RunEvent.run_id == "run_success")))
        statuses = {event.status for event in events}
        assert "provisioning" in statuses
        assert "running" in statuses
        assert "succeeded" in statuses


def test_process_queued_run_failure() -> None:
    init_db()
    _reset_runs()
    with Session(engine) as session:
        run = Run(
            id="run_failure",
            model_name="model",
            dataset_uri="s3://dataset",
            compute_target="aws",
            trainer="qlora-sft",
            config_json='{"force_fail": true}',
            status="queued",
        )
        session.add(run)
        session.commit()

    with Session(engine) as session:
        processed = process_next_queued_run(session)
        assert processed is True

    with Session(engine) as session:
        saved = session.exec(select(Run).where(Run.id == "run_failure")).first()
        assert saved is not None
        assert saved.status == "failed"
        assert saved.failure_category == "synthetic_failure"
        assert saved.suggested_fix is not None
        artifacts = list(session.exec(select(Artifact).where(Artifact.run_id == "run_failure")))
        assert len(artifacts) == 1
        assert artifacts[0].kind == "failure_log"
        events = list(session.exec(select(RunEvent).where(RunEvent.run_id == "run_failure")))
        statuses = {event.status for event in events}
        assert "provisioning" in statuses
        assert "running" in statuses
        assert "failed" in statuses
        failed_events = [event for event in events if event.event_type == "run_failed"]
        assert failed_events
        metadata = json.loads(failed_events[-1].metadata_json)
        assert isinstance(metadata.get("confidence"), float)
        assert metadata.get("source_snippet")


def test_process_queued_run_retry_then_fail() -> None:
    init_db()
    _reset_runs()
    with Session(engine) as session:
        run = Run(
            id="run_retry_then_fail",
            model_name="model",
            dataset_uri="s3://dataset",
            compute_target="aws",
            trainer="qlora-sft",
            config_json='{"force_fail": true, "max_attempts": 2}',
            status="queued",
        )
        session.add(run)
        session.commit()

    with Session(engine) as session:
        processed = process_next_queued_run(session)
        assert processed is True

    with Session(engine) as session:
        saved = session.exec(select(Run).where(Run.id == "run_retry_then_fail")).first()
        assert saved is not None
        assert saved.status == "queued"
        events = list(session.exec(select(RunEvent).where(RunEvent.run_id == "run_retry_then_fail")))
        event_types = {event.event_type for event in events}
        assert "retry_scheduled" in event_types

    with Session(engine) as session:
        processed = process_next_queued_run(session)
        assert processed is True

    with Session(engine) as session:
        saved = session.exec(select(Run).where(Run.id == "run_retry_then_fail")).first()
        assert saved is not None
        assert saved.status == "failed"
        events = list(session.exec(select(RunEvent).where(RunEvent.run_id == "run_retry_then_fail")))
        event_types = [event.event_type for event in events]
        assert event_types.count("attempt_started") == 2
        assert "run_failed" in event_types
