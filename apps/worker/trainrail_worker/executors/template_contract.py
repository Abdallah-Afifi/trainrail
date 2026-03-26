def validate_template_contract(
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
