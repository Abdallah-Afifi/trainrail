"""Precheck service for validating run configurations before launch."""

from typing import Literal

from trainrail_api.compatibility_matrix import CompatibilityMatrix, TemplateRequirements
from trainrail_api.schemas.runs import RunPrecheckRequest, RunPrecheckResponse


# Resource constraints per environment profile (VRAM in GB)
ENVIRONMENT_VRAM_LIMITS = {
    "ep_tier1_cpu": 0,  # CPU only
    "ep_tier2_cuda12": 24,
    "ep_tier3_cuda12": 48,
    "ep_tier4_h100": 80,
}

# Estimated VRAM usage by model size and batch size (GB per billion params)
VRAM_PER_BILLION_PARAMS = 2.0  # Rough estimate for training (varies by precision, optimizer, etc.)
MODEL_PARAM_BILLIONS = {
    "meta-llama/Llama-2-7b": 7,
    "meta-llama/Llama-2-13b": 13,
    "meta-llama/Llama-3-8B": 8,
    "meta-llama/Llama-3-70B": 70,
    "mistralai/Mistral-7B": 7,
}


class PrecheckService:
    """Service for validating run configurations before launch."""
    
    def __init__(self):
        self.compatibility_matrix = CompatibilityMatrix()
    
    def precheck(self, request: RunPrecheckRequest) -> RunPrecheckResponse:
        """Validate a run configuration and return detailed feedback."""
        response = RunPrecheckResponse(
            is_compatible=True,
            is_ready_to_launch=True,
            compatibility_check={},
            errors=[],
            warnings=[],
            suggested_fixes=[],
        )
        
        # 1. Check template-trainer-executor compatibility
        self._check_compatibility(request, response)
        
        # 2. Check config requirements
        self._check_config_requirements(request, response)
        
        # 3. Check resource constraints
        self._check_resource_constraints(request, response)
        
        # 4. Finalize status
        response.is_compatible = len(response.errors) == 0
        response.is_ready_to_launch = response.is_compatible and len(response.warnings) == 0
        
        return response
    
    def _check_compatibility(self, request: RunPrecheckRequest, response: RunPrecheckResponse) -> None:
        """Check if template-trainer-executor combination is valid."""
        is_compatible = self.compatibility_matrix.is_compatible(
            template_type=request.template_type,
            trainer=request.trainer,
            executor_backend=request.executor_backend,
        )
        
        response.compatibility_check["template_trainer_executor"] = is_compatible
        
        if not is_compatible:
            response.is_compatible = False
            
            # Get suggestions
            compatible_trainers = self.compatibility_matrix.get_compatible_trainers(
                template_type=request.template_type,
                executor_backend=request.executor_backend,
            )
            compatible_executors = self.compatibility_matrix.get_compatible_executors(
                template_type=request.template_type,
                trainer=request.trainer,
            )
            
            error_msg = (
                f"Trainer '{request.trainer}' is incompatible with template "
                f"'{request.template_type}' on executor '{request.executor_backend}'"
            )
            response.errors.append(error_msg)
            
            if compatible_trainers:
                response.compatible_trainers = compatible_trainers
                suggestion = (
                    f"For template '{request.template_type}' on '{request.executor_backend}', "
                    f"use one of: {', '.join(compatible_trainers)}"
                )
                response.suggested_fixes.append(suggestion)
            
            if compatible_executors:
                response.compatible_executors = compatible_executors
                suggestion = (
                    f"Trainer '{request.trainer}' is compatible with executors: "
                    f"{', '.join(compatible_executors)}"
                )
                response.suggested_fixes.append(suggestion)
    
    def _check_config_requirements(self, request: RunPrecheckRequest, response: RunPrecheckResponse) -> None:
        """Check config has all required keys for the template."""
        # Validate keys
        missing_keys, extra_keys = self.compatibility_matrix.validate_required_keys(
            template_type=request.template_type,
            provided_keys=request.run_config.keys(),
        )
        
        response.compatibility_check["config_validation"] = len(missing_keys) == 0
        
        if missing_keys:
            response.missing_required_keys = list(missing_keys)
            error_msg = f"Missing required config keys: {', '.join(sorted(missing_keys))}"
            response.errors.append(error_msg)
            
            suggestions = []
            for key in sorted(missing_keys):
                suggestions.append(f"Add '{key}' to run config")
            response.suggested_fixes.extend(suggestions)
        
        if extra_keys:
            response.extra_keys = list(extra_keys)
            warning_msg = f"Unused config keys will be ignored: {', '.join(sorted(extra_keys))}"
            response.warnings.append(warning_msg)
            
            suggestion = f"Remove unused keys or they will be silently ignored: {', '.join(sorted(extra_keys))}"
            response.suggested_fixes.append(suggestion)
    
    def _check_resource_constraints(self, request: RunPrecheckRequest, response: RunPrecheckResponse) -> None:
        """Check if run fits within resource constraints of environment."""
        # Only check if we have GPU environment
        if "cpu" in request.environment_profile_id.lower():
            response.compatibility_check["resource_check"] = True
            return
        
        vram_limit = ENVIRONMENT_VRAM_LIMITS.get(request.environment_profile_id, 24)
        
        # Estimate required VRAM
        model_str = request.run_config.get("model", "")
        batch_size = request.run_config.get("batch_size", 1)
        
        # Use provided estimate if available, otherwise calculate
        required_vram = request.expected_vram_gb
        if required_vram is None:
            required_vram = self._estimate_vram(model_str, batch_size)
        
        if required_vram > vram_limit:
            response.compatibility_check["resource_check"] = False
            warning_msg = (
                f"Estimated VRAM usage ({required_vram:.1f}GB) exceeds environment limit "
                f"({vram_limit}GB) for {request.environment_profile_id}"
            )
            response.warnings.append(warning_msg)
            
            # Suggest reduced batch size
            suggested_batch = max(1, int(batch_size * vram_limit / required_vram))
            suggestion = (
                f"Try reducing batch_size from {batch_size} to {suggested_batch} "
                f"(estimated usage: {required_vram * suggested_batch / batch_size:.1f}GB)"
            )
            response.suggested_fixes.append(suggestion)
        else:
            response.compatibility_check["resource_check"] = True
    
    def _estimate_vram(self, model_str: str, batch_size: int) -> float:
        """Estimate VRAM usage in GB."""
        # Get model size, default to 7B if unknown
        param_billions = MODEL_PARAM_BILLIONS.get(model_str, 7)
        
        # Base VRAM: model params + optimizer states + gradients + batch
        # Rough formula: (params * 2 bytes) + (optimizer * 8 bytes) + (gradients * 2 bytes) + batch
        base_vram = param_billions * (VRAM_PER_BILLION_PARAMS + 2)
        
        # Scale with batch size (linear approximation)
        batch_multiplier = 1 + (batch_size - 1) * 0.05  # Batch adds ~5% per increment
        
        return base_vram * batch_multiplier
