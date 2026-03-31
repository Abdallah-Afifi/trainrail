"""
Precheck Service - Validates run configuration compatibility before execution.
Ensures template, trainer, executor, and resource constraints are satisfied.
"""

from trainrail_api.schemas.runs import RunPrecheckRequest, RunPrecheckResponse


# Compatibility matrix: (template_type, trainer) -> compatible executors
COMPATIBILITY_MATRIX = {
    ("sft", "qlora-sft"): ["local", "container"],
    ("sft", "sft"): ["local", "container"],
    ("dpo", "dpo"): ["container"],
    ("dpo", "dpo-trainer"): ["container"],
    ("preference_optimization", "preference-optimization"): ["container", "distributed"],
    ("preference_optimization", "orpo"): ["container", "distributed"],
}

# Template requirements: template_type -> required config keys
TEMPLATE_CONFIG_REQUIREMENTS = {
    "sft": ["epochs", "batch_size", "learning_rate"],
    "dpo": ["epochs", "beta", "reference_model", "learning_rate"],
    "preference_optimization": ["preference_weight", "learning_rate"],
}

# Executor resource constraints (in GB)
EXECUTOR_RESOURCE_CONSTRAINTS = {
    "local": {"min_ram": 8, "min_vram": 0},
    "container": {"min_ram": 16, "min_vram": 8},
    "distributed": {"min_ram": 32, "min_vram": 16},
}


class PrecheckService:
    """Service for validating run configuration compatibility before execution."""
    
    def precheck(
        self,
        request: RunPrecheckRequest,
    ) -> RunPrecheckResponse:
        """
        Validate run configuration compatibility.
        
        Checks:
        1. Template/trainer compatibility with executor
        2. Required config keys for template type
        3. Resource constraint satisfaction
        
        Returns response with compatibility status and any errors/fixes.
        """
        errors = []
        suggested_fixes = []
        
        # Check template/trainer/executor compatibility
        self._check_compatibility(request, errors, suggested_fixes)
        
        # Check config requirements
        self._check_config_requirements(request, errors, suggested_fixes)
        
        # Check resource constraints
        self._check_resource_constraints(request, errors, suggested_fixes)
        
        is_compatible = len(errors) == 0
        
        return RunPrecheckResponse(
            is_compatible=is_compatible,
            errors=errors,
            suggested_fixes=suggested_fixes,
        )
    
    def _check_compatibility(
        self,
        request: RunPrecheckRequest,
        errors: list[str],
        suggested_fixes: list[str],
    ) -> None:
        """Check if template/trainer/executor combination is compatible."""
        key = (request.template_type, request.trainer)
        
        if key not in COMPATIBILITY_MATRIX:
            errors.append(
                f"Trainer '{request.trainer}' not compatible with template '{request.template_type}'"
            )
            compatible = [
                t[1] for t in COMPATIBILITY_MATRIX.keys()
                if t[0] == request.template_type
            ]
            if compatible:
                suggested_fixes.append(
                    f"Use one of these trainers for {request.template_type}: {', '.join(compatible)}"
                )
            return
        
        allowed_executors = COMPATIBILITY_MATRIX[key]
        if request.executor_backend not in allowed_executors:
            errors.append(
                f"Executor '{request.executor_backend}' not compatible with "
                f"template '{request.template_type}' + trainer '{request.trainer}'"
            )
            suggested_fixes.append(
                f"Use one of these executors: {', '.join(allowed_executors)}"
            )
    
    def _check_config_requirements(
        self,
        request: RunPrecheckRequest,
        errors: list[str],
        suggested_fixes: list[str],
    ) -> None:
        """Check if run config has all required keys for template type."""
        required_keys = TEMPLATE_CONFIG_REQUIREMENTS.get(request.template_type, [])
        
        if not required_keys:
            return
        
        config = request.run_config or {}
        missing_keys = [k for k in required_keys if k not in config]
        
        if missing_keys:
            errors.append(
                f"Missing required config keys for {request.template_type} template: "
                f"{', '.join(missing_keys)}"
            )
            suggested_fixes.append(
                f"Provide these config keys: {', '.join(missing_keys)}"
            )
    
    def _check_resource_constraints(
        self,
        request: RunPrecheckRequest,
        errors: list[str],
        suggested_fixes: list[str],
    ) -> None:
        """
        Check if executor has sufficient resources.
        This is a basic check - actual resource validation happens at runtime.
        """
        constraints = EXECUTOR_RESOURCE_CONSTRAINTS.get(request.executor_backend)
        
        if not constraints:
            return
        
        # Note: In a real implementation, you'd fetch actual available resources
        # from the environment profile. For now, this is a schema/compatibility check.
        
        # Example validation (would need actual resource data in a real scenario):
        # if available_vram < constraints["min_vram"]:
        #     errors.append(f"Insufficient VRAM for {request.executor_backend}")
        #     suggested_fixes.append(f"Minimum {constraints['min_vram']}GB VRAM required")
