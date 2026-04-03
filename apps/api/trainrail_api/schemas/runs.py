from datetime import datetime
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field

RunStatus = Literal["queued", "provisioning", "running", "succeeded", "failed"]
TemplateType = Literal["sft", "dpo", "preference_optimization"]
BudgetTier = Literal["small", "medium", "large"]
GuardrailResult = Literal["pass", "warn", "block"]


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


class RunConfigRecommendationRequest(BaseModel):
    model_name: str
    dataset_version_id: str
    template_type: TemplateType
    budget_tier: BudgetTier = "medium"
    trainer: str | None = None


class RunConfigRecommendationResponse(BaseModel):
    template_type: TemplateType
    trainer: str
    recommended_config: dict = Field(default_factory=dict)
    rationale: list[str] = Field(default_factory=list)


class RunDryValidationRequest(BaseModel):
    dataset_version_id: str
    template_type: TemplateType
    trainer: str
    config: dict = Field(default_factory=dict)
    environment_profile_version_id: str | None = None
    guardrail_mode: Literal["warn", "block"] = "warn"


class RunDryValidationResponse(BaseModel):
    result: GuardrailResult
    risk_score: int = Field(ge=0, le=100)
    issues: list[str] = Field(default_factory=list)
    recommended_actions: list[str] = Field(default_factory=list)


class QuickLaunchRequest(BaseModel):
    model_name: str
    dataset_version_id: str
    goal: Literal["chat_sft", "alignment_dpo", "preference_optimization"]
    budget_tier: BudgetTier = "medium"
    environment_profile_version_id: str
    compute_target: str | None = None
    config_overrides: dict = Field(default_factory=dict)
    guardrail_mode: Literal["warn", "block"] = "block"


class QuickLaunchResponse(BaseModel):
    run_id: str
    status: RunStatus
    created_at: datetime
    training_template_id: str
    template_type: TemplateType
    trainer: str
    recommended_config: dict = Field(default_factory=dict)
    guardrail_result: GuardrailResult
    risk_score: int = Field(ge=0, le=100)
    issues: list[str] = Field(default_factory=list)


class RunPrecheckRequest(BaseModel):
    template_type: TemplateType
    trainer: str
    executor_backend: str = Field(..., description="local, container, or distributed")
    environment_profile_id: str
    run_config: dict = Field(default_factory=dict)


class RunPrecheckResponse(BaseModel):
    is_compatible: bool
    errors: list[str] = Field(default_factory=list)
    suggested_fixes: list[str] = Field(default_factory=list)


def new_run_id() -> str:
    return f"run_{uuid4().hex[:12]}"
