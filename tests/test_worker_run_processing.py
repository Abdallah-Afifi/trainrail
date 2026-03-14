import json

from sqlalchemy import text
from sqlmodel import Session, delete, select

from trainrail_api.db import engine, init_db
from trainrail_api.models.artifact import Artifact
from trainrail_api.models.eval_job import EvalJob, EvalResult
from trainrail_api.models.run import Run
from trainrail_api.models.run_event import RunEvent
from trainrail_api.models.run_template_link import RunTemplateLink
from trainrail_api.models.training_template import TrainingTemplate
from trainrail_worker.jobs.run_worker import process_next_queued_run


def _reset_runs() -> None:
    with Session(engine) as session:
        # Break circular FK between run.eval_job_id and eval_job.run_id before bulk deletes.
        session.exec(text("UPDATE run SET eval_job_id = NULL"))
        session.exec(delete(EvalResult))
        session.exec(delete(EvalJob))
        session.exec(delete(Artifact))
        session.exec(delete(RunEvent))
        session.exec(delete(RunTemplateLink))
        session.exec(delete(TrainingTemplate))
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
        assert "eval_summary" in kinds
        events = list(session.exec(select(RunEvent).where(RunEvent.run_id == "run_success")))
        statuses = {event.status for event in events}
        assert "provisioning" in statuses
        assert "running" in statuses
        assert "evaluating" in statuses
        assert "succeeded" in statuses
        evaluated_events = [event for event in events if event.event_type == "run_evaluated"]
        assert evaluated_events
        summary = json.loads(evaluated_events[-1].metadata_json).get("summary", {})
        assert isinstance(summary.get("quality"), float)
        assert isinstance(summary.get("overall"), float)


def test_eval_summary_includes_baseline_comparison() -> None:
    init_db()
    _reset_runs()
    with Session(engine) as session:
        session.add(
            Run(
                id="run_baseline",
                model_name="model",
                dataset_uri="s3://dataset",
                compute_target="aws",
                trainer="qlora-sft",
                config_json='{"epochs": 1}',
                status="succeeded",
            )
        )
        session.add(
            Artifact(
                run_id="run_baseline",
                kind="eval_summary",
                uri="s3://trainrail-artifacts/run_baseline/eval-summary.json",
                metadata_json='{"summary": {"overall": 85.0}}',
            )
        )
        session.add(
            Run(
                id="run_with_baseline",
                model_name="model",
                dataset_uri="s3://dataset",
                compute_target="aws",
                trainer="qlora-sft",
                config_json='{"epochs": 1, "baseline_run_id": "run_baseline", "eval_quality_score": 90, "eval_safety_score": 92}',
                status="queued",
            )
        )
        session.commit()

    with Session(engine) as session:
        processed = process_next_queued_run(session)
        assert processed is True

    with Session(engine) as session:
        eval_artifact = session.exec(
            select(Artifact)
            .where(Artifact.run_id == "run_with_baseline")
            .where(Artifact.kind == "eval_summary")
        ).first()
        assert eval_artifact is not None
        metadata = json.loads(eval_artifact.metadata_json)
        baseline = metadata.get("baseline", {})
        assert baseline.get("baseline_run_id") == "run_baseline"
        assert baseline.get("baseline_overall") == 85.0
        assert isinstance(baseline.get("delta_overall"), float)
        assert baseline.get("status") in {"regressed", "improved", "stable"}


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
        ranked = metadata.get("ranked_fix_suggestions")
        assert isinstance(ranked, list)
        assert ranked
        assert "category" in ranked[0]
        assert "remediation" in ranked[0]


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


def test_process_dpo_template_run_success() -> None:
    init_db()
    _reset_runs()
    with Session(engine) as session:
        template = TrainingTemplate(
            id="tmpl_dpo",
            name="dpo-default-v1",
            template_type="dpo",
            spec_json='{"required_config_keys": ["epochs", "beta", "reference_model"]}',
        )
        run = Run(
            id="run_dpo_success",
            model_name="model",
            dataset_uri="s3://dataset",
            compute_target="aws",
            trainer="dpo",
            config_json='{"epochs": 1, "beta": 0.1, "reference_model": "meta-llama/Llama-3-8B"}',
            status="queued",
        )
        session.add(template)
        session.add(run)
        session.add(RunTemplateLink(run_id=run.id, training_template_id=template.id))
        session.commit()

    with Session(engine) as session:
        processed = process_next_queued_run(session)
        assert processed is True

    with Session(engine) as session:
        saved = session.exec(select(Run).where(Run.id == "run_dpo_success")).first()
        assert saved is not None
        assert saved.status == "succeeded"
        artifacts = list(session.exec(select(Artifact).where(Artifact.run_id == "run_dpo_success")))
        kinds = {artifact.kind for artifact in artifacts}
        assert "eval_summary" in kinds
        events = list(session.exec(select(RunEvent).where(RunEvent.run_id == "run_dpo_success")))
        completed = [event for event in events if event.event_type == "run_completed"]
        assert completed
        metadata = json.loads(completed[-1].metadata_json)
        assert metadata["training_template_type"] == "dpo"


def test_process_dpo_template_run_contract_failure() -> None:
    init_db()
    _reset_runs()
    with Session(engine) as session:
        template = TrainingTemplate(
            id="tmpl_dpo_fail",
            name="dpo-default-v1",
            template_type="dpo",
            spec_json='{"required_config_keys": ["epochs", "beta", "reference_model"]}',
        )
        run = Run(
            id="run_dpo_contract_fail",
            model_name="model",
            dataset_uri="s3://dataset",
            compute_target="aws",
            trainer="dpo",
            config_json='{"epochs": 1, "reference_model": "meta-llama/Llama-3-8B"}',
            status="queued",
        )
        session.add(template)
        session.add(run)
        session.add(RunTemplateLink(run_id=run.id, training_template_id=template.id))
        session.commit()

    with Session(engine) as session:
        processed = process_next_queued_run(session)
        assert processed is True

    with Session(engine) as session:
        saved = session.exec(select(Run).where(Run.id == "run_dpo_contract_fail")).first()
        assert saved is not None
        assert saved.status == "failed"
        assert saved.failure_category == "template_contract_violation"


def test_process_container_backend_success() -> None:
    init_db()
    _reset_runs()
    with Session(engine) as session:
        run = Run(
            id="run_container_success",
            model_name="model",
            dataset_uri="s3://dataset",
            compute_target="aws",
            trainer="qlora-sft",
            config_json='{"executor_backend": "container", "container_image": "pytorch/pytorch:2.2.0-cuda12.1-cudnn8-runtime", "epochs": 1}',
            status="queued",
        )
        session.add(run)
        session.commit()

    with Session(engine) as session:
        processed = process_next_queued_run(session)
        assert processed is True

    with Session(engine) as session:
        saved = session.exec(select(Run).where(Run.id == "run_container_success")).first()
        assert saved is not None
        assert saved.status == "succeeded"


def test_process_container_backend_missing_image_fails() -> None:
    init_db()
    _reset_runs()
    with Session(engine) as session:
        run = Run(
            id="run_container_missing_image",
            model_name="model",
            dataset_uri="s3://dataset",
            compute_target="aws",
            trainer="qlora-sft",
            config_json='{"executor_backend": "container", "epochs": 1}',
            status="queued",
        )
        session.add(run)
        session.commit()

    with Session(engine) as session:
        processed = process_next_queued_run(session)
        assert processed is True

    with Session(engine) as session:
        saved = session.exec(select(Run).where(Run.id == "run_container_missing_image")).first()
        assert saved is not None
        assert saved.status == "failed"
        assert saved.failure_category == "container_config_error"


def test_process_unsupported_executor_backend_fails() -> None:
    init_db()
    _reset_runs()
    with Session(engine) as session:
        run = Run(
            id="run_unknown_backend",
            model_name="model",
            dataset_uri="s3://dataset",
            compute_target="aws",
            trainer="qlora-sft",
            config_json='{"executor_backend": "cluster", "epochs": 1}',
            status="queued",
        )
        session.add(run)
        session.commit()

    with Session(engine) as session:
        processed = process_next_queued_run(session)
        assert processed is True

    with Session(engine) as session:
        saved = session.exec(select(Run).where(Run.id == "run_unknown_backend")).first()
        assert saved is not None
        assert saved.status == "failed"
        assert saved.failure_category == "executor_backend_unsupported"


def test_process_run_stop_loss_duration_triggered() -> None:
    init_db()
    _reset_runs()
    with Session(engine) as session:
        run = Run(
            id="run_stop_loss_duration",
            model_name="model",
            dataset_uri="s3://dataset",
            compute_target="aws",
            trainer="qlora-sft",
            config_json='{"epochs": 1, "simulated_runtime_minutes": 15, "max_duration_minutes": 5}',
            status="queued",
        )
        session.add(run)
        session.commit()

    with Session(engine) as session:
        processed = process_next_queued_run(session)
        assert processed is True

    with Session(engine) as session:
        saved = session.exec(select(Run).where(Run.id == "run_stop_loss_duration")).first()
        assert saved is not None
        assert saved.status == "failed"
        assert saved.failure_category == "stop_loss"
        assert saved.suggested_fix is not None
        assert "duration" in saved.suggested_fix.lower()

        failure_log = session.exec(
            select(Artifact)
            .where(Artifact.run_id == "run_stop_loss_duration")
            .where(Artifact.kind == "failure_log")
        ).first()
        assert failure_log is not None
        failure_meta = json.loads(failure_log.metadata_json)
        assert isinstance(failure_meta.get("actual_duration_minutes"), (int, float))
        assert isinstance(failure_meta.get("actual_cost_usd"), (int, float))

        failed_event = session.exec(
            select(RunEvent)
            .where(RunEvent.run_id == "run_stop_loss_duration")
            .where(RunEvent.event_type == "run_failed")
            .order_by(RunEvent.created_at.desc())
        ).first()
        assert failed_event is not None
        event_meta = json.loads(failed_event.metadata_json)
        assert event_meta.get("failure_category") == "stop_loss"
        assert isinstance(event_meta.get("actual_duration_minutes"), (int, float))
        assert isinstance(event_meta.get("actual_cost_usd"), (int, float))


def test_process_run_stop_loss_budget_triggered() -> None:
    init_db()
    _reset_runs()
    with Session(engine) as session:
        run = Run(
            id="run_stop_loss_budget",
            model_name="model",
            dataset_uri="s3://dataset",
            compute_target="prod-cluster",
            trainer="qlora-sft",
            config_json='{"epochs": 1, "simulated_runtime_minutes": 20, "max_budget_usd": 1.0}',
            status="queued",
        )
        session.add(run)
        session.commit()

    with Session(engine) as session:
        processed = process_next_queued_run(session)
        assert processed is True

    with Session(engine) as session:
        saved = session.exec(select(Run).where(Run.id == "run_stop_loss_budget")).first()
        assert saved is not None
        assert saved.status == "failed"
        assert saved.failure_category == "stop_loss"
        assert saved.suggested_fix is not None
        assert "cost" in saved.suggested_fix.lower()

        failure_log = session.exec(
            select(Artifact)
            .where(Artifact.run_id == "run_stop_loss_budget")
            .where(Artifact.kind == "failure_log")
        ).first()
        assert failure_log is not None
        failure_meta = json.loads(failure_log.metadata_json)
        assert isinstance(failure_meta.get("actual_duration_minutes"), (int, float))
        assert isinstance(failure_meta.get("actual_cost_usd"), (int, float))

        failed_event = session.exec(
            select(RunEvent)
            .where(RunEvent.run_id == "run_stop_loss_budget")
            .where(RunEvent.event_type == "run_failed")
            .order_by(RunEvent.created_at.desc())
        ).first()
        assert failed_event is not None
        event_meta = json.loads(failed_event.metadata_json)
        assert event_meta.get("failure_category") == "stop_loss"
        assert isinstance(event_meta.get("actual_duration_minutes"), (int, float))
        assert isinstance(event_meta.get("actual_cost_usd"), (int, float))
