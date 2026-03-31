import json

from sqlmodel import Session, select

from trainrail_api.models.run_event import RunEvent


def record_run_event(
    session: Session,
    run_id: str,
    event_type: str,
    status: str,
    message: str,
    metadata: dict | None = None,
) -> RunEvent:
    event = RunEvent(
        run_id=run_id,
        event_type=event_type,
        status=status,
        message=message,
        metadata_json=json.dumps(metadata or {}, sort_keys=True),
    )
    session.add(event)
    session.commit()
    session.refresh(event)
    return event


def list_run_events(session: Session, run_id: str) -> list[RunEvent]:
    return list(
        session.exec(
            select(RunEvent).where(RunEvent.run_id == run_id).order_by(RunEvent.created_at)
        )
    )
