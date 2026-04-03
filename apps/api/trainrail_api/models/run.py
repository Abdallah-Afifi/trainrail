from datetime import datetime, timezone
from uuid import uuid4
from enum import Enum

from sqlalchemy import CheckConstraint
from sqlmodel import Field, SQLModel


class RunStatus(str, Enum):
    """Status values for training runs."""
    PENDING_APPROVAL = "pending_approval"
    QUEUED = "queued"
    PROVISIONING = "provisioning"
    RUNNING = "running"
    EVALUATING = "evaluating"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class Run(SQLModel, table=True):
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending_approval','queued','provisioning','running','evaluating','succeeded','failed')",
            name="ck_run_status",
        ),
    )

    id: str = Field(default_factory=lambda: f"run_{uuid4().hex[:12]}", primary_key=True)
    model_name: str
    dataset_uri: str
    compute_target: str
    trainer: str
    config_json: str = Field(
        description="JSON object with training configuration. "
        "Expected structure: {"
        '"epochs": int, "batch_size": int, "learning_rate": float, '
        '"optimizer": string, "warmup_steps": int}'
    )
    status: str = Field(default="queued", index=True)
    failure_category: str | None = None
    suggested_fix: str | None = None
    
    # Evaluation and promotion gating (Gap 2& 3)
    eval_job_id: str | None = Field(default=None, foreign_key="eval_job.id", description="Linked evaluation job")
    promotion_blocked: bool = Field(default=False, index=True, description="Whether run is blocked from promotion")
    promotion_blocked_reason: str | None = Field(default=None, description="Reason for promotion block")
    
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), index=True)
