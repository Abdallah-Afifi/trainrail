import json

from sqlmodel import Session, select

from trainrail_api.models.dataset_version import DatasetVersion
from trainrail_api.models.environment_profile_version import EnvironmentProfileVersion
from trainrail_api.models.run import Run
from trainrail_api.models.run_dataset_link import RunDatasetLink
from trainrail_api.models.run_environment_link import RunEnvironmentLink
from trainrail_api.models.run_event import RunEvent
from trainrail_api.schemas.runs import RunCreateRequest, RunResponse, RunStatusResponse, new_run_id
from trainrail_api.services.environment_service import has_passing_validation_for_version
from trainrail_api.services.queue_service import enqueue_run
from trainrail_api.services.run_event_service import list_run_events, record_run_event


def create_run(session: Session, payload: RunCreateRequest) -> RunResponse:
    dataset_version = session.exec(
        select(DatasetVersion).where(DatasetVersion.id == payload.dataset_version_id)
    ).first()
    if not dataset_version:
        raise ValueError("Dataset version not found")

    if not payload.environment_profile_version_id:
        raise ValueError("Validated environment profile version is required")

    environment_profile_version = session.exec(
        select(EnvironmentProfileVersion).where(
            EnvironmentProfileVersion.id == payload.environment_profile_version_id
        )
    ).first()
    if not environment_profile_version:
        raise ValueError("Environment profile version not found")

    if not has_passing_validation_for_version(session, environment_profile_version.id):
        raise ValueError("Environment profile version must be validated before run creation")

    run = Run(
        id=new_run_id(),
        model_name=payload.model_name,
        dataset_uri=dataset_version.source_uri,
        compute_target=payload.compute_target,
        trainer=payload.trainer,
        config_json=json.dumps(payload.config, sort_keys=True),
        status="queued",
    )
    session.add(run)
    session.commit()
    session.refresh(run)

    session.add(RunDatasetLink(run_id=run.id, dataset_version_id=dataset_version.id))
    session.add(
        RunEnvironmentLink(
            run_id=run.id,
            environment_profile_version_id=environment_profile_version.id,
        )
    )
    session.commit()

    record_run_event(
        session,
        run_id=run.id,
        event_type="run_created",
        status=run.status,
        message="Run created and queued",
        metadata={
            "trainer": run.trainer,
            "dataset_version_id": dataset_version.id,
            "environment_profile_version_id": environment_profile_version.id,
            "environment_profile_validated": True,
        },
    )
    enqueue_run(run.id)
    return RunResponse(run_id=run.id, status=run.status, created_at=run.created_at)


def get_run(session: Session, run_id: str) -> RunStatusResponse | None:
    run = session.exec(select(Run).where(Run.id == run_id)).first()
    if not run:
        return None

    failure_confidence = None
    failure_source_snippet = None
    latest_failure_event = (
        session.exec(
            select(RunEvent)
            .where(RunEvent.run_id == run_id)
            .where(RunEvent.event_type.in_(["retry_scheduled", "run_failed"]))
            .order_by(RunEvent.created_at.desc())
        ).first()
    )
    if latest_failure_event:
        try:
            metadata = json.loads(latest_failure_event.metadata_json)
        except json.JSONDecodeError:
            metadata = {}
        failure_confidence = metadata.get("confidence")
        failure_source_snippet = metadata.get("source_snippet")

    return RunStatusResponse(
        run_id=run_id,
        status=run.status,
        failure_category=run.failure_category,
        suggested_fix=run.suggested_fix,
        failure_confidence=failure_confidence,
        failure_source_snippet=failure_source_snippet,
    )


def get_run_events(session: Session, run_id: str) -> list[dict] | None:
    run = session.exec(select(Run).where(Run.id == run_id)).first()
    if not run:
        return None

    events = list_run_events(session, run_id)
    timeline: list[dict] = []
    for event in events:
        try:
            metadata = json.loads(event.metadata_json)
        except json.JSONDecodeError:
            metadata = {}

        timeline.append(
            {
                "id": event.id,
                "run_id": event.run_id,
                "event_type": event.event_type,
                "status": event.status,
                "message": event.message,
                "metadata_json": event.metadata_json,
                "metadata": metadata,
                "dataset_version_id": metadata.get("dataset_version_id"),
                "environment_profile_version_id": metadata.get("environment_profile_version_id"),
                "created_at": event.created_at.isoformat(),
            }
        )
    return timeline
