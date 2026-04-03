from trainrail_api.schemas.common_types import TemplateType


TEMPLATE_REQUIRED_CONFIG_KEYS: dict[TemplateType, list[str]] = {
    "sft": ["epochs"],
    "dpo": ["epochs", "beta", "reference_model"],
    "preference_optimization": ["epochs", "preference_weight"],
}


TEMPLATE_ALLOWED_TRAINERS: dict[TemplateType, list[str]] = {
    "sft": ["qlora-sft", "sft"],
    "dpo": ["dpo"],
    "preference_optimization": ["preference-optimization", "orpo"],
}