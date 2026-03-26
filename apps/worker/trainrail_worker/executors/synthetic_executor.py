import json

from trainrail_api.models.run import Run


def execute_training(run: Run, template_type: str | None = None) -> tuple[bool, str | None, str | None]:
    """Synthetic executor for v0 that simulates success/failure from config."""
    try:
        cfg = json.loads(run.config_json)
    except json.JSONDecodeError:
        return False, "config_parse_error", "Ensure run config is valid JSON"

    template_ok, template_category, template_fix = _validate_template_contract(cfg, template_type)
    if not template_ok:
        return False, template_category, template_fix

    if cfg.get("force_fail", False):
        return False, "synthetic_failure", "Remove force_fail or fix the failing training config"

    return True, None, None


def _validate_template_contract(
    config: dict,
    template_type: str | None,
) -> tuple[bool, str | None, str | None]:
    if template_type is None:
        return True, None, None

    required_keys_by_template = {
        "sft": ["epochs", "lr"],
        "dpo": ["epochs", "beta", "reference_model"],
        "preference_optimization": ["epochs", "preference_weight"],
    }
    required_keys = required_keys_by_template.get(template_type, [])
    missing = [key for key in required_keys if key not in config]
    if missing:
        return (
            False,
            "template_contract_violation",
            f"Missing required config keys for {template_type}: {', '.join(missing)}",
        )
    return True, None, None
