from sqlmodel import Session, select

from trainrail_api.models.run import Run
from trainrail_api.models.run_event import RunEvent


def get_metrics(session: Session) -> dict:
    runs = list(session.exec(select(Run)))
    events = list(session.exec(select(RunEvent)))

    runs_by_status: dict[str, int] = {}
    failures_by_category: dict[str, int] = {}
    event_counts: dict[str, int] = {}

    for run in runs:
        runs_by_status[run.status] = runs_by_status.get(run.status, 0) + 1
        if run.failure_category:
            failures_by_category[run.failure_category] = (
                failures_by_category.get(run.failure_category, 0) + 1
            )

    for event in events:
        event_counts[event.event_type] = event_counts.get(event.event_type, 0) + 1

    return {
        "total_runs": len(runs),
        "runs_by_status": runs_by_status,
        "failures_by_category": failures_by_category,
        "events_by_type": event_counts,
        "retry_metrics": {
            "scheduled_retries": event_counts.get("retry_scheduled", 0),
            "attempts_started": event_counts.get("attempt_started", 0),
        },
    }
