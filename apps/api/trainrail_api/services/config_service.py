"""Configuration service for providing defaults with dynamic fallbacks."""

from typing import Any, Literal


# Default configurations per template type
TEMPLATE_CONFIG_DEFAULTS = {
    "sft": {
        "learning_rate": 2e-4,
        "epochs": 3,
        "batch_size": 4,
        "gradient_accumulation_steps": 4,
        "max_seq_len": 2048,
        "warmup_ratio": 0.1,
        "weight_decay": 0.01,
        "logging_steps": 10,
        "save_steps": 500,
        "eval_steps": 100,
    },
    "dpo": {
        "learning_rate": 5e-5,
        "epochs": 2,
        "batch_size": 4,
        "gradient_accumulation_steps": 8,
        "max_seq_len": 2048,
        "beta": 0.1,  # DPO beta parameter
        "reference_model": "meta-llama/Llama-3-8B",
        "warmup_ratio": 0.1,
        "weight_decay": 0.01,
        "logging_steps": 10,
        "save_steps": 500,
        "eval_steps": 100,
    },
    "preference_optimization": {
        "learning_rate": 5e-5,
        "epochs": 2,
        "batch_size": 4,
        "gradient_accumulation_steps": 8,
        "max_seq_len": 2048,
        "preference_weight": 0.5,
        "warmup_ratio": 0.1,
        "weight_decay": 0.01,
        "logging_steps": 10,
        "save_steps": 500,
        "eval_steps": 100,
    },
}

# Per-trainer overrides
TRAINER_CONFIG_OVERRIDES = {
    "qlora-sft": {
        "lora_rank": 8,
        "lora_alpha": 16,
        "lora_dropout": 0.05,
    },
    "lora-sft": {
        "lora_rank": 16,
        "lora_alpha": 32,
        "lora_dropout": 0.05,
    },
    "full-finetune": {
        # No LoRA parameters for full fine-tuning
    },
    "dpo-trainer": {
        "dpo_beta": 0.1,
    },
}

# Dynamic VRAM-based config adjustments
# Reduces batch size for smaller models/limited VRAM
VRAM_BASED_ADJUSTMENTS = {
    "low": {  # <16GB VRAM
        "batch_size": 1,
        "gradient_accumulation_steps": 8,
        "max_seq_len": 1024,
    },
    "medium": {  # 16-48GB VRAM
        "batch_size": 4,
        "gradient_accumulation_steps": 4,
        "max_seq_len": 2048,
    },
    "high": {  # >48GB VRAM
        "batch_size": 8,
        "gradient_accumulation_steps": 2,
        "max_seq_len": 4096,
    },
}

TEMPLATE_REQUIRED_KEYS = {
    "sft": {"epochs", "batch_size", "learning_rate", "max_seq_len"},
    "dpo": {"epochs", "batch_size", "learning_rate", "max_seq_len", "beta", "reference_model"},
    "preference_optimization": {"epochs", "batch_size", "learning_rate", "max_seq_len", "preference_weight"},
}


class ConfigService:
    """Service for managing run configurations with dynamic defaults and fallbacks."""
    
    @staticmethod
    def apply_defaults(
        run_config: dict,
        template_type: Literal["sft", "dpo", "preference_optimization"],
        trainer: str,
        vram_tier: str | None = None,
    ) -> dict:
        """
        Apply default configuration values with hardcoded fallback.
        
        Returns a new dict with:
        1. User-provided values (highest priority)
        2. Trainer-specific overrides
        3. VRAM-based adjustments (if tier provided)
        4. Template defaults (lowest priority)
        """
        result = {}
        
        # Start with template defaults
        template_defaults = TEMPLATE_CONFIG_DEFAULTS.get(template_type, {})
        result.update(template_defaults)
        
        # Apply VRAM-based adjustments if provided
        if vram_tier and vram_tier in VRAM_BASED_ADJUSTMENTS:
            vram_adjustments = VRAM_BASED_ADJUSTMENTS[vram_tier]
            result.update(vram_adjustments)
        
        # Apply trainer-specific overrides
        trainer_overrides = TRAINER_CONFIG_OVERRIDES.get(trainer, {})
        result.update(trainer_overrides)
        
        # Apply user-provided config (highest priority)
        result.update(run_config)
        
        return result
    
    @staticmethod
    def get_required_keys(template_type: Literal["sft", "dpo", "preference_optimization"]) -> set[str]:
        """Get the set of config keys required for a template type."""
        return set(TEMPLATE_REQUIRED_KEYS.get(template_type, set()))
    
    @staticmethod
    def get_missing_keys(
        provided_config: dict,
        template_type: Literal["sft", "dpo", "preference_optimization"],
    ) -> set[str]:
        """Identify missing required config keys."""
        required = ConfigService.get_required_keys(template_type)
        provided = set(provided_config.keys())
        return required - provided
    
    @staticmethod
    def suggest_value(
        key: str,
        template_type: Literal["sft", "dpo", "preference_optimization"],
        trainer: str | None = None,
    ) -> Any:
        """
        Suggest a value for a missing config key.
        Uses trainer-specific overrides, then template defaults.
        """
        # Check trainer overrides first
        if trainer:
            trainer_overrides = TRAINER_CONFIG_OVERRIDES.get(trainer, {})
            if key in trainer_overrides:
                return trainer_overrides[key]
        
        # Fall back to template defaults
        template_defaults = TEMPLATE_CONFIG_DEFAULTS.get(template_type, {})
        return template_defaults.get(key)
    
    @staticmethod
    def fill_missing_keys(
        run_config: dict,
        template_type: Literal["sft", "dpo", "preference_optimization"],
        trainer: str,
    ) -> dict:
        """
        Fill missing config keys with default values.
        Returns a new dict with all required keys populated.
        """
        result = dict(run_config)  # Copy user config
        
        required_keys = ConfigService.get_required_keys(template_type)
        for key in required_keys:
            if key not in result:
                default_value = ConfigService.suggest_value(key, template_type, trainer)
                if default_value is not None:
                    result[key] = default_value
        
        return result
    
    @staticmethod
    def validate_and_apply_defaults(
        run_config: dict,
        template_type: Literal["sft", "dpo", "preference_optimization"],
        trainer: str,
        vram_tier: str | None = None,
    ) -> tuple[dict, list[str]]:
        """
        Validate config and apply defaults.
        Returns (merged_config, warnings).
        """
        warnings = []
        
        # Check for missing keys
        missing = ConfigService.get_missing_keys(run_config, template_type)
        if missing:
            warnings.append(
                f"Missing config keys: {', '.join(sorted(missing))}. "
                f"Using defaults."
            )
        
        # Apply all defaults
        merged = ConfigService.apply_defaults(
            run_config,
            template_type,
            trainer,
            vram_tier,
        )
        
        return merged, warnings
