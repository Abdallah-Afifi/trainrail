from sqlmodel import Session, select

from trainrail_api.services.failure_classifier import classify_failure
from trainrail_api.models.run import Run
from trainrail_api.services.artifact_service import record_artifact
from trainrail_api.services.run_event_service import record_run_event
from trainrail_worker.executors.synthetic_executor import execute_training
from trainrail_worker.state_machine import transition_run


def process_next_queued_run(session: Session) -> bool:
    run = session.exec(select(Run).where(Run.status == "queued").order_by(Run.created_at)).first()
    if not run:
        return False
    return _process_run(session, run)


def process_run_by_id(session: Session, run_id: str) -> bool:
    run = session.exec(select(Run).where(Run.id == run_id)).first()
    if not run:
        return False

    if run.status != "queued":
        return False

    return _process_run(session, run)


def _process_run(session: Session, run: Run) -> bool:

    transition_run(run, "provisioning")
    session.add(run)
    session.commit()
    record_run_event(
        session,
        run_id=run.id,
        event_type="status_transition",
        status=run.status,
        message="Run moved to provisioning",
    )

    transition_run(run, "running")
    session.add(run)
    session.commit()
    record_run_event(
        session,
        run_id=run.id,
        event_type="status_transition",
        status=run.status,
        message="Run moved to running",
    )

    ok, category, fix = execute_training(run)
    if ok:
        transition_run(run, "succeeded")
        run.failure_category = None
        run.suggested_fix = None
        record_artifact(
            session,
            run_id=run.id,
            kind="checkpoint",
            uri=f"s3://trainrail-artifacts/{run.id}/checkpoint-last",
            metadata={"step": "final", "trainer": run.trainer},
        )
        record_artifact(
            session,
            run_id=run.id,
            kind="model",
            uri=f"s3://trainrail-artifacts/{run.id}/model-final",
            metadata={"format": "safetensors"},
        )
        record_run_event(
            session,
            run_id=run.id,
            event_type="run_completed",
            status=run.status,
            message="Run completed successfully",
        )
    else:
        transition_run(run, "failed")
        fallback_category, fallback_fix = classify_failure([str(category), str(fix)])
        run.failure_category = category or fallback_category
        run.suggested_fix = fix or fallback_fix
        record_artifact(
            session,
            run_id=run.id,
            kind="failure_log",
            uri=f"s3://trainrail-artifacts/{run.id}/failure-log.txt",
            metadata={"category": run.failure_category},
        )
        record_run_event(
            session,
            run_id=run.id,
            event_type="run_failed",
            status=run.status,
            message="Run failed during execution",
            metadata={"failure_category": run.failure_category},
        )

    session.add(run)
    session.commit()
    return True
