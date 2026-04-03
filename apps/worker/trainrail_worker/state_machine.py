from trainrail_api.models.run import Run

ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "queued": {"provisioning"},
    "provisioning": {"running", "failed"},
    "running": {"queued", "evaluating", "failed"},
    "evaluating": {"succeeded", "failed"},
    "succeeded": set(),
    "failed": set(),
}


def transition_run(run: Run, next_status: str) -> None:
    allowed = ALLOWED_TRANSITIONS.get(run.status, set())
    if next_status not in allowed:
        raise ValueError(f"Invalid transition from {run.status} to {next_status}")
    run.status = next_status
