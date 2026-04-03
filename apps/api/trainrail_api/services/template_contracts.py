from trainrail_api.schemas.common_types import TemplateType


TEMPLATE_REQUIRED_CONFIG_KEYS: dict[TemplateType, list[str]] = {
    "sft": ["learning_rate", "epochs"],
    "dpo": ["learning_rate", "epochs", "reference_model", "policy_model"],
    "preference_optimization": ["learning_rate", "epochs", "reference_model", "policy_model"],
}


TEMPLATE_ALLOWED_TRAINERS: dict[TemplateType, list[str]] = {
    "sft": ["qlora-sft", "sft"],
    "dpo": ["dpo"],
    "preference_optimization": ["preference-optimization", "orpo"],
}