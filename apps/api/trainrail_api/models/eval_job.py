"""Evaluation job models for post-run evaluation with gating."""
from datetime import datetime
from sqlmodel import SQLModel, Field, Column, DateTime, ForeignKey
from sqlalchemy import JSON
from typing import Optional
from enum import Enum


class EvalStatus(str, Enum):
    """Status of evaluation job."""
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class EvalJob(SQLModel, table=True):
    """Post-run evaluation job for model quality assessment."""
    
    __tablename__ = "eval_jobs"
    
    id: Optional[int] = Field(default=None, primary_key=True)
    
    # ==================
    # Relationship to run
    # ==================
    run_id: int = Field(
        foreign_key="run.id",
        index=True,
        description="Associated training run"
    )
    
    # ==================
    # Status tracking
    # ==================
    status: EvalStatus = Field(
        default=EvalStatus.PENDING,
        index=True,
        description="Current evaluation status"
    )
    
    # ==================
    # Evaluation config
    # ==================
    eval_template_type: str = Field(
        default="default",
        description="Type of evaluation (e.g., 'classification', 'summarization')"
    )
    eval_config_json: dict = Field(
        default_factory=dict,
        sa_column=Column(JSON),
        description="Evaluation configuration parameters"
    )
    
    eval_dataset_version_id: Optional[int] = Field(
        default=None,
        foreign_key="dataset_version.id",
        description="Optional evaluation dataset version"
    )
    
    # ==================
    # Results
    # ==================
    eval_results: dict = Field(
        default_factory=dict,
        sa_column=Column(JSON),
        description="Evaluation results, e.g. {'accuracy': 0.92, 'f1': 0.88}"
    )
    eval_metrics_json: dict = Field(
        default_factory=dict,
        sa_column=Column(JSON),
        description="Full evaluation metrics output"
    )
    
    # ==================
    # Thresholds for gating
    # ==================
    threshold_config_json: dict = Field(
        default_factory=dict,
        sa_column=Column(JSON),
        description="Gating thresholds, e.g. {'min_accuracy': 0.90}"
    )
    thresholds_met: bool = Field(
        default=False,
        description="Whether eval results meet all thresholds"
    )
    
    # ==================
    # Timestamps
    # ==================
    created_at: datetime = Field(
        default_factory=datetime.utcnow,
        sa_column=Column(DateTime, index=True),
        description="When eval job was created"
    )
    started_at: Optional[datetime] = Field(
        default=None,
        sa_column=Column(DateTime),
        description="When evaluation started"
    )
    completed_at: Optional[datetime] = Field(
        default=None,
        sa_column=Column(DateTime),
        description="When evaluation completed"
    )
    
    # ==================
    # Failure info
    # ==================
    error_message: Optional[str] = Field(
        default=None,
        description="Error details if eval failed"
    )
    
    def __repr__(self) -> str:
        return (
            f"EvalJob(id={self.id}, run_id={self.run_id}, "
            f"status={self.status.value}, thresholds_met={self.thresholds_met})"
        )


class EvalResult(SQLModel, table=True):
    """Individual evaluation result metric."""
    
    __tablename__ = "eval_results"
    
    id: Optional[int] = Field(default=None, primary_key=True)
    
    # ==================
    # Relationship
    # ==================
    eval_job_id: int = Field(
        foreign_key="eval_job.id",
        index=True,
        description="Parent evaluation job"
    )
    
    # ==================
    # Result details
    # ==================
    metric_name: str = Field(
        index=True,
        description="Name of metric (e.g., 'accuracy', 'f1_score')"
    )
    metric_value: float = Field(
        description="Computed metric value"
    )
    metric_unit: str = Field(
        default="",
        description="Unit of measurement (e.g., 'accuracy', 'tokens/sec')"
    )
    
    # ==================
    # Metadata
    # ==================
    created_at: datetime = Field(
        default_factory=datetime.utcnow,
        sa_column=Column(DateTime),
        description="When result was recorded"
    )
    
    def __repr__(self) -> str:
        return (
            f"EvalResult(eval_job_id={self.eval_job_id}, "
            f"{self.metric_name}={self.metric_value} {self.metric_unit})"
        )
