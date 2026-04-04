from datetime import datetime

from pydantic import BaseModel, Field
from trainrail_api.schemas.common_types import PromotionState, TemplateType


class TrainingTemplateCreateRequest(BaseModel):
    name: str = Field(..., examples=["sft-default-v1"])
    template_type: TemplateType
    required_config_keys: list[str] = Field(default_factory=list)
    allowed_trainers: list[str] = Field(default_factory=list)
    description: str | None = None


class TrainingTemplateResponse(BaseModel):
    training_template_id: str
    name: str
    template_type: TemplateType
    required_config_keys: list[str]
    allowed_trainers: list[str]
    description: str | None = None
    promotion_state: PromotionState = "draft"
    created_at: datetime


class TemplatePromotionUpdateRequest(BaseModel):
    state: PromotionState
    actor_role: str = Field(default="admin")
    notes: str | None = None


class TemplatePromotionActionRequest(BaseModel):
    actor_role: str = Field(default="approver")
    notes: str | None = None


class RunContractValidationRequest(BaseModel):
    trainer: str
    config: dict = Field(default_factory=dict)


class RunContractValidationResponse(BaseModel):
    training_template_id: str
    template_type: TemplateType
    result: str
    missing_config_keys: list[str]
    trainer_allowed: bool
    remediation: list[str]
