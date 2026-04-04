from trainrail_api.models.run import Run

from trainrail_worker.executors.template_contract import validate_template_contract


def execute_training(
    run: Run,
    config: dict,
    template_type: str | None = None,
    required_keys: list[str] | None = None,
) -> tuple[bool, str | None, str | None]:
    """Container-style adapter that validates container-specific run requirements."""
    template_ok, template_category, template_fix = validate_template_contract(
        config,
        template_type,
        required_keys=required_keys,
    )
    if not template_ok:
        return False, template_category, template_fix

    if not config.get("container_image"):
        return (
            False,
            "container_config_error",
            "Set container_image when using executor_backend=container",
        )

    if config.get("force_fail", False):
        return (
            False,
            "container_runtime_error",
            "Inspect container logs and image dependencies",
        )

    return True, None, None
