from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

TemplateType = Literal["sft", "dpo", "preference_optimization"]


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
    created_at: datetime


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
