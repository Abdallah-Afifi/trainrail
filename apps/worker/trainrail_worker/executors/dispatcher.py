import json

from trainrail_api.models.run import Run

from trainrail_worker.executors.container_executor import execute_training as execute_container_training
from trainrail_worker.executors.synthetic_executor import execute_training as execute_synthetic_training


_ALLOWED_BACKENDS = {"synthetic", "container", "local", "distributed"}


def execute_training(
    run: Run,
    template_type: str | None = None,
    required_keys: list[str] | None = None,
) -> tuple[bool, str | None, str | None]:
    try:
        cfg = json.loads(run.config_json)
    except json.JSONDecodeError:
        return False, "config_parse_error", "Ensure run config is valid JSON"

    backend = str(cfg.get("executor_backend", "synthetic"))
    if backend not in _ALLOWED_BACKENDS:
        return (
            False,
            "executor_backend_unsupported",
            f"Use one of supported backends: {', '.join(sorted(_ALLOWED_BACKENDS))}",
        )

    if backend in {"container", "distributed"}:
        return execute_container_training(
            run,
            cfg,
            template_type=template_type,
            required_keys=required_keys,
        )

    return execute_synthetic_training(
        run,
        cfg,
        template_type=template_type,
        required_keys=required_keys,
    )
