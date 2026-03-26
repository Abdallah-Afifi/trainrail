from datetime import datetime, timezone

from trainrail_api.schemas.runs import RunCreateRequest, RunResponse, RunStatusResponse, new_run_id

# v0 in-memory store; replace with DB repository.
RUNS: dict[str, dict] = {}


def create_run(payload: RunCreateRequest) -> RunResponse:
    run_id = new_run_id()
    now = datetime.now(timezone.utc)
    RUNS[run_id] = {
        "run_id": run_id,
        "status": "queued",
        "created_at": now,
        "payload": payload.model_dump(),
        "failure_category": None,
        "suggested_fix": None,
    }
    return RunResponse(run_id=run_id, status="queued", created_at=now)


def get_run(run_id: str) -> RunStatusResponse | None:
    run = RUNS.get(run_id)
    if not run:
        return None
    return RunStatusResponse(
        run_id=run_id,
        status=run["status"],
        failure_category=run["failure_category"],
        suggested_fix=run["suggested_fix"],
    )
