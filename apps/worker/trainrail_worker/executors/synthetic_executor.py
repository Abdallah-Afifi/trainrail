import json

from trainrail_api.models.run import Run


def execute_training(run: Run) -> tuple[bool, str | None, str | None]:
    """Synthetic executor for v0 that simulates success/failure from config."""
    try:
        cfg = json.loads(run.config_json)
    except json.JSONDecodeError:
        return False, "config_parse_error", "Ensure run config is valid JSON"

    if cfg.get("force_fail", False):
        return False, "synthetic_failure", "Remove force_fail or fix the failing training config"

    return True, None, None
