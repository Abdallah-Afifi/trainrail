from trainrail_api.models.run import Run
from trainrail_worker.executors.template_contract import validate_template_contract


def execute_training(
    run: Run,
    config: dict,
    template_type: str | None = None,
    required_keys: list[str] | None = None,
) -> tuple[bool, str | None, str | None]:
    """Synthetic executor for v0 that simulates success/failure from config."""
    template_ok, template_category, template_fix = validate_template_contract(
        config,
        template_type,
        required_keys=required_keys,
    )
    if not template_ok:
        return False, template_category, template_fix

    if config.get("force_fail", False):
        return False, "synthetic_failure", "Remove force_fail or fix the failing training config"

    return True, None, None
