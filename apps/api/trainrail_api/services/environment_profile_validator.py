"""
Environment Profile Validator Service
Unified validation for environment profile compatibility with template/trainer/config.
"""

import json
from dataclasses import dataclass

from sqlmodel import Session

from trainrail_api.models.environment_profile_version import EnvironmentProfileVersion
from trainrail_api.services.environment_recommender import analyze_profile_drift


@dataclass
class ValidationResult:
    """Result of environment profile validation."""
    passed: bool
    warnings: list[str]
    errors: list[str]
    drift_detected: bool = False


class EnvironmentProfileValidator:
    """Validates environment profile compatibility with run requirements."""
    
    # Template compatibility matrix
    TEMPLATE_EXECUTOR_COMPATIBILITY = {
        "sft": ["container", "local", "distributed"],
        "dpo": ["container", "distributed"],
        "preference_optimization": ["container", "distributed"],
    }
    
    # Trainer requirements (VRAM overhead)
    TRAINER_VRAM_OVERHEAD = {
        "qlora-sft": 1.0,  # Minimal overhead
        "lora-sft": 1.5,   # Moderate overhead
        "full-finetune": 2.5,  # Full model + gradients
        "dpo-trainer": 2.0,  # Reference model + policy model
        "dpo-reference": 1.0,  # Reference only
    }
    
    @staticmethod
    def validate_for_run(
        session: Session,
        profile_version: EnvironmentProfileVersion,
        template_type: str,
        trainer: str,
        executor_backend: str,
        run_config: dict,
    ) -> ValidationResult:
        """
        Comprehensive validation of environment profile for a specific run.
        
        Checks:
        1. Template/executor compatibility
        2. Trainer/framework compatibility
        3. VRAM sufficiency
        4. Framework/CUDA versions compatible
        5. Profile drift status
        """
        warnings = []
        errors = []
        drift_detected = False
        
        # 1. Template/executor compatibility
        compatible_executors = EnvironmentProfileValidator.TEMPLATE_EXECUTOR_COMPATIBILITY.get(
            template_type, []
        )
        if executor_backend not in compatible_executors:
            errors.append(
                f"Template '{template_type}' is not compatible with executor '{executor_backend}'. "
                f"Compatible executors: {', '.join(compatible_executors)}"
            )
        
        # 2. Trainer/framework compatibility
        trainer_reqs = _get_trainer_framework_requirements(trainer)
        if profile_version.framework not in trainer_reqs.get("supported_frameworks", ["pytorch"]):
            errors.append(
                f"Trainer '{trainer}' requires framework {trainer_reqs.get('supported_frameworks')}, "
                f"but profile has '{profile_version.framework}'"
            )
        
        # 3. VRAM sufficiency
        try:
            required_vram = _estimate_required_vram(
                run_config.get("model", "unknown"),
                template_type,
                trainer,
            )
            
            if profile_version.recommended_vram_gb is None:
                # CPU-only environment, cannot run GPU workloads
                if required_vram > 0:
                    errors.append(
                        f"Profile is CPU-only but run requires {required_vram:.1f}GB VRAM"
                    )
            else:
                if profile_version.recommended_vram_gb < required_vram:
                    warnings.append(
                        f"VRAM may be insufficient: {profile_version.recommended_vram_gb}GB available, "
                        f"{required_vram:.1f}GB recommended"
                    )
                elif profile_version.recommended_vram_gb < (required_vram * 1.2):
                    warnings.append(
                        f"VRAM is tight: {profile_version.recommended_vram_gb}GB available, "
                        f"{required_vram:.1f}GB needed"
                    )
        except Exception as e:
            warnings.append(f"Could not estimate VRAM requirement: {e}")
        
        # 4. Framework/CUDA version compatibility
        if "cuda" in profile_version.cuda_version.lower():
            cuda_major = profile_version.cuda_version.split(".")[0]
            if trainer == "dpo-trainer" and cuda_major < "11":
                warnings.append(
                    f"DPO trainer works best with CUDA >= 11.0, profile has CUDA {profile_version.cuda_version}"
                )
        
        # 5. Check for profile drift
        try:
            drift_analysis = analyze_profile_drift(session, profile_version.profile_id)
            if drift_analysis and drift_analysis.drift_detected:
                drift_detected = True
                warnings.append(
                    f"Profile drift detected: validation success rate dropped {drift_analysis.drift_confidence:.0%}. "
                    f"Consider updating the profile version."
                )
        except Exception:
            # Drift analysis failed, continue without it
            pass
        
        passed = len(errors) == 0
        
        return ValidationResult(
            passed=passed,
            warnings=warnings,
            errors=errors,
            drift_detected=drift_detected,
        )


def _get_trainer_framework_requirements(trainer: str) -> dict:
    """Get framework requirements for a specific trainer."""
    requirements = {
        "qlora-sft": {"supported_frameworks": ["pytorch"]},
        "lora-sft": {"supported_frameworks": ["pytorch"]},
        "full-finetune": {"supported_frameworks": ["pytorch"]},
        "dpo-trainer": {"supported_frameworks": ["pytorch"]},
        "dpo-reference": {"supported_frameworks": ["pytorch"]},
    }
    
    return requirements.get(trainer, {"supported_frameworks": ["pytorch"]})


def _estimate_required_vram(model_name: str, template_type: str, trainer: str) -> float:
    """
    Dynamically estimate required VRAM, with hardcoded fallback.
    
    First tries to look up in model registry (if available),
    falls back to hardcoded mapping.
    """
    # Try dynamic lookup (future: replace with actual model registry)
    try:
        # Could call a model registry service here
        # dynamic_vram = MODEL_REGISTRY.get_vram_requirement(model_name, trainer)
        # if dynamic_vram:
        #     return dynamic_vram
        pass
    except Exception:
        pass
    
    # Fallback to hardcoded mapping
    HARDCODED_VRAM_MAPPING = {
        # Model → {trainer → VRAM}
        "meta-llama/Llama-2-7b": {
            "qlora-sft": 6.0,
            "lora-sft": 10.0,
            "full-finetune": 16.0,
            "dpo-trainer": 12.0,
        },
        "meta-llama/Llama-2-13b": {
            "qlora-sft": 8.0,
            "lora-sft": 16.0,
            "full-finetune": 24.0,
            "dpo-trainer": 16.0,
        },
        "meta-llama/Llama-2-70b": {
            "qlora-sft": 24.0,
            "lora-sft": 48.0,
            "full-finetune": 80.0,
            "dpo-trainer": 48.0,
        },
        "meta-llama/Llama-3-8B": {
            "qlora-sft": 8.0,
            "lora-sft": 12.0,
            "full-finetune": 18.0,
            "dpo-trainer": 16.0,
        },
        "mistralai/Mistral-7B": {
            "qlora-sft": 6.0,
            "lora-sft": 9.0,
            "full-finetune": 14.0,
            "dpo-trainer": 12.0,
        },
    }
    
    # Apply recipe multiplier
    template_multipliers = {
        "sft": 1.0,
        "dpo": 2.0,
        "preference_optimization": 2.5,
    }
    multiplier = template_multipliers.get(template_type, 1.0)
    
    # Look up model-specific VRAM
    base_vram = HARDCODED_VRAM_MAPPING.get(model_name, {}).get(trainer, 8.0)
    
    return base_vram * multiplier
