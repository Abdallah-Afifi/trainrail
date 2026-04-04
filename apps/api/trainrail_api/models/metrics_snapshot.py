from datetime import datetime
from sqlmodel import SQLModel, Field, Column, DateTime
from sqlalchemy import JSON
from typing import Optional
from enum import Enum


class WindowType(str, Enum):
    """Type of metrics collection window."""
    BASELINE = "baseline"
    MEASUREMENT = "measurement"


class MetricsSnapshot(SQLModel, table=True):
    """Periodic snapshot of KPI metrics for Phase 2 compliance tracking."""
    
    __tablename__ = "metrics_snapshots"
    
    id: Optional[int] = Field(default=None, primary_key=True)
    
    # ======================
    # Timestamp and window info
    # ======================
    snapshot_datetime: datetime = Field(
        default_factory=datetime.utcnow,
        sa_column=Column(DateTime, index=True),
        description="When snapshot was created"
    )
    window_type: WindowType = Field(
        default=WindowType.MEASUREMENT,
        description="Whether this is a baseline or measurement window"
    )
    window_start: datetime = Field(
        sa_column=Column(DateTime),
        description="Start of measurement window"
    )
    window_end: datetime = Field(
        sa_column=Column(DateTime),
        description="End of measurement window"
    )
    
    # ======================
    # Milestone 1: DatasetOps
    # ======================
    m1_total_runs: int = Field(default=0)
    m1_dataset_linked_runs: int = Field(default=0)
    m1_dataset_linked_pct: float = Field(default=0.0)
    m1_reproducibility_audit_pass_rate: float = Field(default=0.0)
    m1_dataset_failure_diagnosis_time_reduction_pct: float = Field(default=0.0)
    
    # ======================
    # Milestone 2: Environment Layer
    # ======================
    m2_total_runs: int = Field(default=0)
    m2_validated_environment_runs: int = Field(default=0)
    m2_validated_environment_pct: float = Field(default=0.0)
    m2_environment_setup_time_minutes: float = Field(default=0.0)
    m2_mismatch_incident_reduction_pct: float = Field(default=0.0)
    
    # ======================
    # Milestone 3: Training Abstraction
    # ======================
    m3_total_runs: int = Field(default=0)
    m3_template_count: int = Field(default=0)
    m3_success_rate_improvement_pct: float = Field(default=0.0)
    m3_mttd_reduction_pct: float = Field(default=0.0)
    
    # ======================
    # Vision-Aligned Features (Tracks A-D)
    # ======================
    track_a_recipe_adoption_pct: float = Field(default=0.0)
    track_a_config_failure_reduction_pct: float = Field(default=0.0)
    track_b_environment_abstraction_pct: float = Field(default=0.0)
    track_b_unified_api_exception_reduction_pct: float = Field(default=0.0)
    track_c_eval_default_pct: float = Field(default=0.0)
    track_c_mttd_reduction_pct: float = Field(default=0.0)
    track_d_budget_overrun_reduction_pct: float = Field(default=0.0)
    track_d_team_workspace_adoption_pct: float = Field(default=0.0)
    
    # ======================
    # Overall metrics
    # ======================
    overall_success_rate: float = Field(default=0.0)
    template_breakdown: dict = Field(
        default_factory=dict,
        sa_column=Column(JSON),
        description="Run count by template type, e.g. {'sft': 2, 'dpo': 3}"
    )
    failure_class_breakdown: dict = Field(
        default_factory=dict,
        sa_column=Column(JSON),
        description="Failure count by class"
    )
    top_failure_class: Optional[str] = Field(
        default=None,
        description="Most common failure class in window"
    )
    
    # ======================
    # Metadata
    # ======================
    created_at: datetime = Field(
        default_factory=datetime.utcnow,
        sa_column=Column(DateTime, index=True)
    )
    
    def __repr__(self) -> str:
        return (
            f"MetricsSnapshot(id={self.id}, window={self.window_type.value}, "
            f"runs={self.m1_total_runs}, success_rate={self.overall_success_rate:.2%})"
        )
