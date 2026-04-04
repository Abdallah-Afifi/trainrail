"""Precheck service for validating run configurations before launch."""

from trainrail_api.compatibility_matrix import CompatibilityMatrix
from trainrail_api.schemas.runs import RunPrecheckRequest, RunPrecheckResponse


ENVIRONMENT_VRAM_LIMITS = {
    "ep_tier1_cpu": 0,
    "ep_tier2_cuda12": 24,
    "ep_tier3_cuda12": 48,
    "ep_tier4_h100": 80,
}

VRAM_PER_BILLION_PARAMS = 2.0
MODEL_PARAM_BILLIONS = {
    "meta-llama/Llama-2-7b": 7,
    "meta-llama/Llama-2-13b": 13,
    "meta-llama/Llama-3-8B": 8,
    "meta-llama/Llama-3-70B": 70,
    "mistralai/Mistral-7B": 7,
}


class PrecheckService:
    """Service for validating run configurations before launch."""

    def __init__(self) -> None:
        self.compatibility_matrix = CompatibilityMatrix()

    def precheck(self, request: RunPrecheckRequest) -> RunPrecheckResponse:
        response = RunPrecheckResponse(
            is_compatible=True,
            is_ready_to_launch=True,
            compatibility_check={},
            errors=[],
            warnings=[],
            suggested_fixes=[],
            compatible_trainers=[],
            compatible_executors=[],
            missing_required_keys=[],
            extra_keys=[],
        )

        self._check_compatibility(request, response)
        self._check_config_requirements(request, response)
        self._check_resource_constraints(request, response)

        response.is_compatible = len(response.errors) == 0
        response.is_ready_to_launch = response.is_compatible and len(response.warnings) == 0
        return response

    def _check_compatibility(self, request: RunPrecheckRequest, response: RunPrecheckResponse) -> None:
        if request.executor_backend == "synthetic":
            response.compatibility_check["template_trainer_executor"] = True
            return

        is_compatible = self.compatibility_matrix.is_compatible(
            template_type=request.template_type,
            trainer=request.trainer,
            executor_backend=request.executor_backend,
        )
        response.compatibility_check["template_trainer_executor"] = is_compatible

        if not is_compatible:
            response.is_compatible = False
            compatible_trainers = self.compatibility_matrix.get_compatible_trainers(
                template_type=request.template_type,
                executor_backend=request.executor_backend,
            )
            compatible_executors = self.compatibility_matrix.get_compatible_executors(
                template_type=request.template_type,
                trainer=request.trainer,
            )

            response.errors.append(
                f"Trainer '{request.trainer}' is incompatible with template '{request.template_type}' on executor '{request.executor_backend}'"
            )

            if compatible_trainers:
                response.compatible_trainers = list(compatible_trainers)
                response.suggested_fixes.append(
                    f"For template '{request.template_type}' on '{request.executor_backend}', use one of: {', '.join(compatible_trainers)}"
                )

            if compatible_executors:
                response.compatible_executors = list(compatible_executors)
                response.suggested_fixes.append(
                    f"Trainer '{request.trainer}' is compatible with executors: {', '.join(compatible_executors)}"
                )

    def _check_config_requirements(self, request: RunPrecheckRequest, response: RunPrecheckResponse) -> None:
        missing_keys, extra_keys = self.compatibility_matrix.validate_required_keys(
            template_type=request.template_type,
            provided_keys=request.run_config.keys(),
        )

        response.compatibility_check["config_validation"] = len(missing_keys) == 0

        if missing_keys:
            response.missing_required_keys = sorted(missing_keys)
            response.errors.append(f"Missing required config keys for {request.template_type} template: {', '.join(sorted(missing_keys))}")
            for key in sorted(missing_keys):
                response.suggested_fixes.append(f"Add '{key}' to run config")

        if extra_keys:
            response.extra_keys = sorted(extra_keys)
            response.warnings.append(
                f"Unused config keys will be ignored: {', '.join(sorted(extra_keys))}"
            )
            response.suggested_fixes.append(
                f"Remove unused keys or they will be silently ignored: {', '.join(sorted(extra_keys))}"
            )

    def _check_resource_constraints(self, request: RunPrecheckRequest, response: RunPrecheckResponse) -> None:
        if "cpu" in request.environment_profile_id.lower() or request.executor_backend == "synthetic":
            response.compatibility_check["resource_check"] = True
            return

        vram_limit = ENVIRONMENT_VRAM_LIMITS.get(request.environment_profile_id, 24)

        model_str = str(request.run_config.get("model", ""))
        try:
            batch_size = int(request.run_config.get("batch_size", 1))
        except (TypeError, ValueError):
            batch_size = 1

        required_vram = request.expected_vram_gb
        if required_vram is None:
            required_vram = self._estimate_vram(model_str, batch_size)

        if required_vram > vram_limit:
            response.compatibility_check["resource_check"] = False
            response.warnings.append(
                f"Estimated VRAM usage ({required_vram:.1f}GB) exceeds environment limit ({vram_limit}GB) for {request.environment_profile_id}"
            )
            suggested_batch = max(1, int(batch_size * vram_limit / required_vram))
            response.suggested_fixes.append(
                f"Try reducing batch_size from {batch_size} to {suggested_batch} (estimated usage: {required_vram * suggested_batch / batch_size:.1f}GB)"
            )
        else:
            response.compatibility_check["resource_check"] = True

    def _estimate_vram(self, model_str: str, batch_size: int) -> float:
        param_billions = MODEL_PARAM_BILLIONS.get(model_str, 7)
        base_vram = param_billions * (VRAM_PER_BILLION_PARAMS + 2)
        batch_multiplier = 1 + (batch_size - 1) * 0.05
        return base_vram * batch_multiplier
