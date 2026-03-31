from datetime import datetime
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field

RunStatus = Literal["queued", "provisioning", "running", "succeeded", "failed"]


class RunCreateRequest(BaseModel):
    model_name: str = Field(..., examples=["meta-llama/Llama-3-8B"])
    dataset_version_id: str = Field(..., examples=["dsv_abcd1234efgh"])
    compute_target: str = Field(..., examples=["aws-us-east-1"])
    trainer: str = Field(..., examples=["qlora-sft"])
    config: dict = Field(default_factory=dict)
    environment_profile_version_id: str | None = Field(
        default=None,
        examples=["epv_abcd1234efgh"],
    )
    training_template_id: str | None = Field(
        default=None,
        examples=["tmpl_abcd1234efgh"],
    )


class RunResponse(BaseModel):
    run_id: str
    status: RunStatus
    created_at: datetime


class RunStatusResponse(BaseModel):
    run_id: str
    status: RunStatus
    failure_category: str | None = None
    suggested_fix: str | None = None
    failure_confidence: float | None = None
    failure_source_snippet: str | None = None


class RunPrecheckRequest(BaseModel):
    """Request to precheck a run configuration before launching."""
    
    template_type: Literal["sft", "dpo", "preference_optimization"]
    trainer: str
    executor_backend: Literal["container", "local", "distributed"]
    environment_profile_id: str = Field(..., examples=["ep_tier2_cuda12"])
    
    # Run configuration
    run_config: dict = Field(
        default_factory=dict,
        examples=[{
            "model": "meta-llama/Llama-2-7b",
            "dataset_version": "dataset:abc123",
            "learning_rate": 2e-4,
            "batch_size": 8,
        }]
    )
    
    # Optional: expected resource utilization (for warnings)
    expected_memory_gb: float | None = Field(default=None, examples=[18.0])
    expected_vram_gb: float | None = Field(default=None, examples=[24.0])


class RunPrecheckResponse(BaseModel):
    """Response from precheck validation."""
    
    is_compatible: bool = Field(..., description="Whether the configuration is compatible")
    is_ready_to_launch: bool = Field(..., description="True if compatible and no errors")
    
    # Validation results
    compatibility_check: dict[str, bool] = Field(
        default_factory=dict,
        description="Individual checks: template_trainer_executor, config_validation, resource_check, etc.",
    )
    
    # Issues found
    errors: list[str] = Field(
        default_factory=list,
        description="Critical errors that prevent launch"
    )
    warnings: list[str] = Field(
        default_factory=list,
        description="Non-critical warnings"
    )
    
    # Helpful suggestions
    suggested_fixes: list[str] = Field(
        default_factory=list,
        description="Suggested fixes for errors and warnings"
    )
    
    # Additional metadata
    compatible_trainers: list[str] | None = Field(
        default=None,
        description="List of compatible trainers if template_trainer check failed"
    )
    compatible_executors: list[str] | None = Field(
        default=None,
        description="List of compatible executors if trainer_executor check failed"
    )
    
    missing_required_keys: list[str] = Field(
        default_factory=list,
        description="Required config keys that are missing"
    )
    extra_keys: list[str] = Field(
        default_factory=list,
        description="Unexpected config keys that won't be used"
    )


def new_run_id() -> str:
    return f"run_{uuid4().hex[:12]}"
