from datetime import datetime
from typing import Any
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field
from trainrail_api.schemas.common_types import (
    BudgetTier,
    ExecutorBackend,
    GuardrailResult,
    PromotionDecision,
    RunStatus,
    TemplateType,
)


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
    promotion_decision: PromotionDecision | None = None
    promotion_reason: str | None = None
    promotion_recorded_at: datetime | None = None


class RunDiagnosisResponse(BaseModel):
    run_id: str
    status: RunStatus
    failure_category: str | None = None
    suggested_fix: str | None = None
    confidence: float | None = None
    source_snippet: str | None = None
    latest_failure_event_type: str | None = None
    ranked_fix_suggestions: list["RankedFixSuggestion"] = Field(default_factory=list)


class RunCloneRequest(BaseModel):
    model_name: str | None = None
    dataset_version_id: str | None = None
    compute_target: str | None = None
    trainer: str | None = None
    config_overrides: dict = Field(default_factory=dict)
    environment_profile_version_id: str | None = None
    training_template_id: str | None = None


class RunCloneResponse(BaseModel):
    source_run_id: str
    run_id: str
    status: RunStatus
    created_at: datetime


class RunComparisonEntry(BaseModel):
    run_id: str
    model_name: str
    status: RunStatus
    trainer: str
    compute_target: str
    dataset_version_id: str | None = None
    environment_profile_version_id: str | None = None
    training_template_id: str | None = None
    config: dict = Field(default_factory=dict)
    failure_category: str | None = None
    suggested_fix: str | None = None


class RunComparisonResponse(BaseModel):
    runs: list[RunComparisonEntry] = Field(default_factory=list)
    differing_fields: list[str] = Field(default_factory=list)
    field_diffs: list["RunFieldDiff"] = Field(default_factory=list)


class RunPromoteResponse(BaseModel):
    run_id: str
    promoted: bool
    reason: str
    scores: "PromotionScores"
    thresholds: "PromotionThresholds"


class RankedFixSuggestion(BaseModel):
    category: str
    confidence: float
    remediation: str
    match_count: int


class RunFieldDiffEntry(BaseModel):
    run_id: str
    value: Any = None


class RunFieldDiff(BaseModel):
    field: str
    values: list[RunFieldDiffEntry] = Field(default_factory=list)


class PromotionScores(BaseModel):
    quality: float
    safety: float
    regression: float
    overall: float


class PromotionThresholds(BaseModel):
    quality: float
    safety: float
    regression: float
    overall: float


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
    executor_backend: ExecutorBackend = Field(
        ...,
        description="local, container, distributed, or synthetic",
    )
    environment_profile_id: str
    run_config: dict = Field(default_factory=dict)
    expected_memory_gb: float | None = None
    expected_vram_gb: float | None = None


class RunPrecheckResponse(BaseModel):
    is_compatible: bool
    is_ready_to_launch: bool = False
    compatibility_check: dict[str, bool] = Field(default_factory=dict)
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    suggested_fixes: list[str] = Field(default_factory=list)
    compatible_trainers: list[str] = Field(default_factory=list)
    compatible_executors: list[str] = Field(default_factory=list)
    missing_required_keys: list[str] = Field(default_factory=list)
    extra_keys: list[str] = Field(default_factory=list)


class RunEstimateRequest(BaseModel):
    model_name: str
    dataset_version_id: str
    template_type: TemplateType
    trainer: str
    environment_profile_version_id: str
    compute_target: str = Field(default="aws-us-east-1")
    org_id: str = Field(default="default")


class CheaperEquivalentConfig(BaseModel):
    label: str
    config_overrides: dict = Field(default_factory=dict)
    estimated_minutes: float
    estimated_cost_usd: float
    savings_percent: float
    tradeoff_note: str


class RunEstimateResponse(BaseModel):
    model_family: str
    template_type: TemplateType
    hardware_tier: str
    estimated_minutes: float
    estimated_cost_usd: float
    confidence: float
    cheaper_equivalents: list[CheaperEquivalentConfig] = Field(default_factory=list)


class RunBudgetPolicyUpsertRequest(BaseModel):
    org_id: str = Field(default="default")
    max_cost_usd: float | None = None
    max_duration_minutes: int | None = None
    enforcement_mode: Literal["warn", "block"] = "warn"


class RunBudgetPolicyResponse(BaseModel):
    policy_id: str
    org_id: str
    max_cost_usd: float | None = None
    max_duration_minutes: int | None = None
    enforcement_mode: Literal["warn", "block"]
    updated_at: datetime


class RunGuardrailCheckRequest(BaseModel):
    estimate_request: RunEstimateRequest


class RunGuardrailCheckResponse(BaseModel):
    result: GuardrailResult
    reasons: list[str] = Field(default_factory=list)
    estimate: RunEstimateResponse


class RunStopLossRequest(BaseModel):
    reason: str = Field(default="manual stop-loss")
    threshold_exceeded: Literal["manual", "budget", "duration"] = "manual"
    actor_role: str = Field(default="admin")


class RunStopLossResponse(BaseModel):
    run_id: str
    stopped: bool
    stop_reason: str
    threshold_exceeded: str
    actual_cost_usd: float | None = None
    actual_duration_minutes: float | None = None


class RunApprovalGateRequest(BaseModel):
    required_roles: list[str] = Field(default_factory=lambda: ["approver"])
    actor_role: str = Field(default="admin")
    notes: str | None = None


class RunApprovalDecisionRequest(BaseModel):
    decision: Literal["approved", "rejected"]
    actor_role: str
    comment: str | None = None


class RunApproveRequest(BaseModel):
    actor_role: str = Field(default="approver")
    comment: str | None = None


class RunRejectRequest(BaseModel):
    actor_role: str = Field(default="approver")
    comment: str | None = None


class RunApprovalGateResponse(BaseModel):
    run_id: str
    status: Literal["pending", "approved", "rejected"]
    required_roles: list[str] = Field(default_factory=list)
    decided_by_role: str | None = None
    decision_comment: str | None = None
    decided_at: datetime | None = None


class RunAnnotationCreateRequest(BaseModel):
    message: str
    author_role: str = Field(default="editor")


class RunAnnotationResponse(BaseModel):
    annotation_id: str
    run_id: str
    message: str
    author_role: str
    created_at: datetime


class DecisionLogEntryResponse(BaseModel):
    entry_id: str
    entity_type: str
    entity_id: str
    action: str
    actor_role: str
    notes: str | None = None
    created_at: datetime


def new_run_id() -> str:
    return f"run_{uuid4().hex[:12]}"
