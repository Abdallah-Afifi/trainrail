from trainrail_api.services.template_contracts import TEMPLATE_REQUIRED_CONFIG_KEYS


def validate_template_contract(
    config: dict,
    template_type: str | None,
    required_keys: list[str] | None = None,
) -> tuple[bool, str | None, str | None]:
    if template_type is None:
        return True, None, None

    effective_required_keys = (
        required_keys
        if required_keys is not None
        else TEMPLATE_REQUIRED_CONFIG_KEYS.get(template_type, [])
    )
    missing = [key for key in effective_required_keys if key not in config]
    if missing:
        return (
            False,
            "template_contract_violation",
            f"Missing required config keys for {template_type}: {', '.join(missing)}",
        )
    return True, None, None
