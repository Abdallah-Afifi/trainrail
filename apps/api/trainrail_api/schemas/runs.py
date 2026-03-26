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


def new_run_id() -> str:
    return f"run_{uuid4().hex[:12]}"
