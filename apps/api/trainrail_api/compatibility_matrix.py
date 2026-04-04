"""
Compatibility Matrix for Templates, Trainers, and Executors.

This module defines and manages the compatibility relationships between:
- Training templates (sft, dpo, preference_optimization)
- Trainers (qlora-sft, lora-sft, full-finetune, dpo-trainer, etc.)
- Executor backends (container, local, distributed)

It provides lookup functions to validate combinations and retrieve requirements.
"""

from dataclasses import dataclass
from typing import Literal

from trainrail_api.services.template_contracts import TEMPLATE_REQUIRED_CONFIG_KEYS

TemplateType = Literal["sft", "dpo", "preference_optimization"]
TrainerType = Literal["qlora-sft", "lora-sft", "full-finetune", "dpo-trainer", "dpo-reference"]
ExecutorBackend = Literal["container", "local", "distributed"]


@dataclass
class TemplateRequirements:
    """Requirements for a specific template type."""
    required_config_keys: list[str]
    optional_config_keys: list[str]
    required_model_count: int  # 1 for SFT, 2 for DPO (model + reference)


@dataclass
class CompatibilityEntry:
    """A single compatibility entry in the matrix."""
    template_type: TemplateType
    trainer: TrainerType
    executor_backend: ExecutorBackend
    is_supported: bool
    documentation_url: str | None = None
    special_requirements: list[str] | None = None


class CompatibilityMatrix:
    """Manages template × trainer × executor compatibility."""

    # Template requirements mapping
    template_requirements = {
        "sft": TemplateRequirements(
            required_config_keys=list(TEMPLATE_REQUIRED_CONFIG_KEYS["sft"]),
            optional_config_keys=["batch_size", "warmup_steps", "weight_decay"],
            required_model_count=1,
        ),
        "dpo": TemplateRequirements(
            required_config_keys=list(TEMPLATE_REQUIRED_CONFIG_KEYS["dpo"]),
            optional_config_keys=["batch_size", "beta", "label_smoothing"],
            required_model_count=2,
        ),
        "preference_optimization": TemplateRequirements(
            required_config_keys=list(TEMPLATE_REQUIRED_CONFIG_KEYS["preference_optimization"]),
            optional_config_keys=["batch_size", "beta"],
            required_model_count=2,
        ),
    }

    # Compatibility matrix: (template, trainer, executor) -> is_supported
    compatibility_entries = [
        # SFT combinations
        CompatibilityEntry("sft", "qlora-sft", "container", True),
        CompatibilityEntry("sft", "qlora-sft", "local", True),
        CompatibilityEntry("sft", "qlora-sft", "distributed", False),
        CompatibilityEntry("sft", "lora-sft", "container", True),
        CompatibilityEntry("sft", "lora-sft", "local", True),
        CompatibilityEntry("sft", "lora-sft", "distributed", False),
        CompatibilityEntry("sft", "full-finetune", "container", False),
        CompatibilityEntry("sft", "full-finetune", "local", True),
        CompatibilityEntry("sft", "full-finetune", "distributed", True),
        CompatibilityEntry("sft", "dpo-trainer", "container", False),
        CompatibilityEntry("sft", "dpo-trainer", "local", False),
        CompatibilityEntry("sft", "dpo-trainer", "distributed", False),
        CompatibilityEntry("sft", "dpo-reference", "container", False),
        CompatibilityEntry("sft", "dpo-reference", "local", False),
        CompatibilityEntry("sft", "dpo-reference", "distributed", False),
        # DPO combinations
        CompatibilityEntry("dpo", "qlora-sft", "container", False),
        CompatibilityEntry("dpo", "qlora-sft", "local", False),
        CompatibilityEntry("dpo", "qlora-sft", "distributed", False),
        CompatibilityEntry("dpo", "lora-sft", "container", False),
        CompatibilityEntry("dpo", "lora-sft", "local", False),
        CompatibilityEntry("dpo", "lora-sft", "distributed", False),
        CompatibilityEntry("dpo", "full-finetune", "container", False),
        CompatibilityEntry("dpo", "full-finetune", "local", False),
        CompatibilityEntry("dpo", "full-finetune", "distributed", False),
        CompatibilityEntry("dpo", "dpo-trainer", "container", True),
        CompatibilityEntry("dpo", "dpo-trainer", "local", True),
        CompatibilityEntry("dpo", "dpo-trainer", "distributed", True),
        CompatibilityEntry("dpo", "dpo-reference", "container", False),
        CompatibilityEntry("dpo", "dpo-reference", "local", False),
        CompatibilityEntry("dpo", "dpo-reference", "distributed", False),
        # Preference optimization combinations
        CompatibilityEntry("preference_optimization", "dpo-trainer", "container", True),
        CompatibilityEntry("preference_optimization", "dpo-trainer", "local", True),
        CompatibilityEntry("preference_optimization", "dpo-trainer", "distributed", True),
        CompatibilityEntry("preference_optimization", "qlora-sft", "container", False),
        CompatibilityEntry("preference_optimization", "qlora-sft", "local", False),
        CompatibilityEntry("preference_optimization", "qlora-sft", "distributed", False),
    ]

    @classmethod
    def is_compatible(cls, template_type: TemplateType, trainer: TrainerType, executor_backend: ExecutorBackend) -> bool:
        """Check if a template/trainer/executor combination is supported."""
        for entry in cls.compatibility_entries:
            if entry.template_type == template_type and entry.trainer == trainer and entry.executor_backend == executor_backend:
                return entry.is_supported
        # Unknown combination is not supported
        return False

    @classmethod
    def get_compatible_trainers(cls, template_type: TemplateType, executor_backend: ExecutorBackend) -> list[TrainerType]:
        """Get all trainers compatible with a template and executor."""
        trainers = []
        for entry in cls.compatibility_entries:
            if entry.template_type == template_type and entry.executor_backend == executor_backend and entry.is_supported:
                if entry.trainer not in trainers:
                    trainers.append(entry.trainer)
        return trainers

    @classmethod
    def get_compatible_executors(cls, template_type: TemplateType, trainer: TrainerType) -> list[ExecutorBackend]:
        """Get all executors compatible with a template and trainer."""
        executors = []
        for entry in cls.compatibility_entries:
            if entry.template_type == template_type and entry.trainer == trainer and entry.is_supported:
                if entry.executor_backend not in executors:
                    executors.append(entry.executor_backend)
        return executors

    @classmethod
    def get_template_requirements(cls, template_type: TemplateType) -> TemplateRequirements:
        """Get the requirements for a template type."""
        return cls.template_requirements.get(
            template_type,
            TemplateRequirements(
                required_config_keys=[],
                optional_config_keys=[],
                required_model_count=1,
            ),
        )

    @classmethod
    def get_entry(cls, template_type: TemplateType, trainer: TrainerType, executor_backend: ExecutorBackend) -> CompatibilityEntry | None:
        """Get the compatibility entry for a combination."""
        for entry in cls.compatibility_entries:
            if entry.template_type == template_type and entry.trainer == trainer and entry.executor_backend == executor_backend:
                return entry
        return None

    @classmethod
    def validate_required_keys(cls, template_type: TemplateType, provided_keys: set | dict) -> tuple[set, set]:
        """
        Validate that all required keys for a template are provided.
        
        Returns: (missing_keys, extra_keys)
        """
        requirements = cls.get_template_requirements(template_type)
        all_allowed_keys = set(requirements.required_config_keys) | set(requirements.optional_config_keys)
        
        # Handle both dict and set input
        if isinstance(provided_keys, dict):
            provided_key_names = set(provided_keys.keys())
        else:
            provided_key_names = set(provided_keys)
        
        missing_keys = set(requirements.required_config_keys) - provided_key_names
        extra_keys = provided_key_names - all_allowed_keys
        
        return missing_keys, extra_keys
