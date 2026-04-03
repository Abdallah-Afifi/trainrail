from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field
from trainrail_api.schemas.common_types import ExecutorBackend, PromotionState, TemplateType


class EnvironmentProfileCreateRequest(BaseModel):
    name: str = Field(..., examples=["pytorch-research"])
    description: str = Field(..., examples=["Standard profile for PyTorch experiments"])


class EnvironmentProfileResponse(BaseModel):
    environment_profile_id: str
    name: str
    description: str
    promotion_state: PromotionState = "draft"
    created_at: datetime


class EnvironmentPromotionUpdateRequest(BaseModel):
    state: PromotionState = Field(..., examples=["approved"])
    actor_role: str = Field(default="admin", examples=["admin"])
    notes: str | None = None


class EnvironmentProfileVersionCreateRequest(BaseModel):
    version_label: str = Field(..., examples=["v1.0.0"])
    framework: str = Field(..., examples=["pytorch-2.2"])
    cuda_version: str = Field(..., examples=["12.1"])
    python_version: str = Field(..., examples=["3.11"])
    toolchain: dict[str, str] = Field(default_factory=dict)


class EnvironmentProfileVersionResponse(BaseModel):
    environment_profile_version_id: str
    environment_profile_id: str
    version_label: str
    framework: str
    cuda_version: str
    python_version: str
    toolchain: dict[str, str]
    content_hash: str
    created_at: datetime


class EnvironmentCheckResult(BaseModel):
    name: str
    passed: bool
    detail: str


class EnvironmentValidationRequest(BaseModel):
    runtime_cuda_version: str | None = Field(default=None, examples=["12.1"])
    runtime_python_version: str | None = Field(default=None, examples=["3.11.8"])
    installed_packages: dict[str, str] = Field(default_factory=dict)


class EnvironmentValidationResponse(BaseModel):
    environment_profile_version_id: str
    result: str
    score: int
    checks: list[EnvironmentCheckResult]
    remediation: list[str]


class EnvironmentValidationRecordResponse(BaseModel):
    validation_id: str
    environment_profile_version_id: str
    result: str
    score: int
    checks: list[EnvironmentCheckResult]
    remediation: list[str]
    validated_at: datetime


class EnvironmentValidationRecordListResponse(BaseModel):
    items: list[EnvironmentValidationRecordResponse]
    total: int
    limit: int | None = None
    offset: int
    next_offset: int | None = None


class EnvironmentValidationSummaryResponse(BaseModel):
    environment_profile_version_id: str
    total_validations: int
    pass_count: int
    fail_count: int
    latest_result: str | None = None
    latest_validated_at: datetime | None = None
    average_score: float | None = None
    median_score: float | None = None


class EnvironmentPresetResponse(BaseModel):
    id: str
    name: str
    hardware_tier: str
    min_cpu_count: int
    recommended_cpu_count: int
    min_ram_gb: int
    recommended_ram_gb: int
    min_vram_gb: int | None
    recommended_vram_gb: int | None
    num_gpus: int
    supports_distributed: bool
    package_constraints: dict[str, str]
    compatible_executors: list[str]
    compatible_templates: list[str]
    is_active: bool
    created_at: datetime


class EnvironmentRecommendationRequest(BaseModel):
    model_family: str = Field(..., examples=["llama-2-7b"], description="Model family (e.g., llama-2-7b, mistral-7b)")
    recipe_type: TemplateType = Field(..., examples=["dpo"], description="Recipe type: sft, dpo, preference_optimization")
    dataset_size: int | None = Field(default=None, examples=[50000], description="Number of samples in dataset (optional)")
    dataset_file_path: str | None = Field(
        default=None,
        examples=["data/train.jsonl", "data/train.zip"],
        description="Optional local dataset file path used to infer dataset_size when omitted",
    )
    training_strategy: str = Field(..., examples=["lora"], description="lora, qlora, or full_finetune")
    preferred_executor: ExecutorBackend | None = Field(
        default=None,
        examples=["container"],
        description="local, container, distributed, or synthetic",
    )


class RecommendedProfileInfo(BaseModel):
    preset_id: str
    name: str
    hardware_tier: str
    reason: str


class EnvironmentRecommendationResponse(BaseModel):
    model_family: str
    recipe_type: str
    training_strategy: str
    recommended_profiles: list[RecommendedProfileInfo] = Field(
        ..., description="Ranked list of recommended presets (best first)"
    )
    reasoning: str = Field(..., description="Explanation of recommendation strategy")
    resource_warnings: list[str] = Field(default_factory=list, description="Potential resource constraint warnings")
    resource_errors: list[str] = Field(default_factory=list, description="Critical resource incompatibilities")


class ProfileDriftAlert(BaseModel):
    profile_version_id: str
    detected: bool
    severity: str = Field(..., description="low, medium, critical")  # low, medium, critical
    current_success_rate: float
    previous_success_rate: float
    change_percentage: float


class ProfileDriftAnalysisResponse(BaseModel):
    profile_id: str
    profile_name: str
    total_validations_7d: int
    current_success_rate: float = Field(..., description="0.0-1.0")
    previous_success_rate: float | None = Field(default=None, description="Success rate from before recent change")
    drift_detected: bool
    drift_confidence: float = Field(..., description="0.0-1.0", examples=[0.92])
    likely_cause: str | None = Field(default=None, description="Root cause analysis if drift detected")
    remediation_steps: list[str] = Field(default_factory=list, description="Suggested actions to resolve drift")
    validation_records_7d: int = Field(..., description="Number of validations in last 7 days")
