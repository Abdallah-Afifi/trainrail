import json

from sqlmodel import Session, select

from trainrail_api.models.run import Run
from trainrail_api.schemas.runs import RunCreateRequest, RunResponse, RunStatusResponse, new_run_id
from trainrail_api.services.queue_service import enqueue_run


def create_run(session: Session, payload: RunCreateRequest) -> RunResponse:
    run = Run(
        id=new_run_id(),
        model_name=payload.model_name,
        dataset_uri=payload.dataset_uri,
        compute_target=payload.compute_target,
        trainer=payload.trainer,
        config_json=json.dumps(payload.config, sort_keys=True),
        status="queued",
    )
    session.add(run)
    session.commit()
    session.refresh(run)
    enqueue_run(run.id)
    return RunResponse(run_id=run.id, status=run.status, created_at=run.created_at)


def get_run(session: Session, run_id: str) -> RunStatusResponse | None:
    run = session.exec(select(Run).where(Run.id == run_id)).first()
    if not run:
        return None
    return RunStatusResponse(
        run_id=run_id,
        status=run.status,
        failure_category=run.failure_category,
        suggested_fix=run.suggested_fix,
    )
