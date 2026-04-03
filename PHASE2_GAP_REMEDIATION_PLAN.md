# Phase 2 Roadmap - Gap Remediation Plan

**Date**: April 3, 2026  
**Status**: Ready for Implementation  
**Priority**: Address before full production rollout

---

## Executive Summary

Your codebase is **95%+ complete** for Phase 2 requirements with full implementation of all three milestones. The remaining gaps are primarily in **measurement infrastructure** and **one missing feature** (evaluation-as-default). This document provides specific, actionable fixes for each gap.

### Quick Stats
- ✅ **Build Scope**: 100% Complete (all 3 milestones)
- ✅ **API Endpoints**: 60+ fully functional
- ✅ **Services**: 20+ business logic services
- ✅ **Tests**: 25 test files with good coverage
- 🔴 **Critical Gaps**: 4 items (all addressable)
- 🟡 **Medium Gaps**: 3 items (optimization/polish)

---

## GAP ANALYSIS BY SEVERITY

## 🔴 CRITICAL GAPS (Must Fix Before Production)

### Gap 1: Automated Metrics Collection Infrastructure
**Impact**: Cannot measure success metrics; roadmap compliance unclear  
**Current State**: Metrics calculated on-demand, no automated snapshots  
**What's Needed**: Daily/weekly automated KPI collection with historical storage

#### Files to Create
- `apps/api/trainrail_api/services/metrics_scheduler.py` - Background metrics collection
- `apps/api/trainrail_api/models/metrics_snapshot.py` - Storage model for snapshots

#### Implementation Details

**[See Section 2 below for code]**

---

### Gap 2: Evaluation-as-Default Feature (Feature 6)
**Impact**: Cannot automatically evaluate trained models; 1/10 vision features incomplete  
**Current State**: Run has eval status enum but no actual eval job dispatch  
**What's Needed**: Post-run eval job creation and lifecycle management

#### Files to Create
- `apps/api/trainrail_api/models/eval_job.py` - Eval job tracking
- `apps/api/trainrail_api/services/eval_service.py` - Eval job creation/management
- `apps/api/trainrail_api/routers/eval_jobs.py` - Eval job API endpoints

#### Files to Modify
- `apps/api/trainrail_api/models/run.py` - Add eval_job_id field
- `apps/worker/trainrail_worker/main.py` - Trigger eval job dispatch
- `apps/api/trainrail_api/routers/runs.py` - Add eval promotion gating

#### Implementation Details

**[See Section 3 below for code]**

---

### Gap 3: Eval Promotion Gating
**Impact**: Can record evals but cannot enforce thresholds for run promotion  
**Current State**: Eval results stored but not used for gating  
**What's Needed**: Policy-based blocking of promotion if eval thresholds not met

#### Files to Modify
- `apps/api/trainrail_api/models/run.py` - Add promotion_blocked_reason
- `apps/api/trainrail_api/services/business_usability_service.py` - Add promotion gate logic

#### Implementation Details

**[See Section 4 below for code]**

---

### Gap 4: Baseline Recording for Metrics
**Impact**: Cannot calculate success rate deltas without baseline  
**Current State**: Metrics collected but no baseline window marked  
**What's Needed**: Track baseline vs measurement windows separately

#### Files to Modify
- `apps/api/trainrail_api/models/metrics_snapshot.py` - Add window_type field (baseline/measurement)
- `scripts/weekly_kpi_snapshot.py` - Add baseline tagging

#### Implementation Details

**[See Section 5 below for code]**

---

## 🟡 MEDIUM GAPS (Recommended for Full Compliance)

### Gap 5: Advanced Executor Backends
**Impact**: Limited execution options; `local` and `distributed` are stubs  
**Current State**: Only `synthetic` and `container` fully implemented  
**Recommended**: Implement `local` executor first (easier than distributed)

**effort**: High | **Priority**: Medium (can continue with container for now)

---

### Gap 6: ML-Based Config/Environment Recommendations  
**Impact**: Heuristic-based defaults may be suboptimal for novel scenarios  
**Current State**: Rules-based recommendations working  
**Recommended**: Collect training data, build learned models  

**Effort**: Very High | **Priority**: Low (heuristics sufficient for MVP)

---

### Gap 7: Metric Measurement Collection Hasn't Started
**Impact**: Cannot report success rates until measurements begin  
**Current State**: Infrastructure ready but no measurement window defined  
**Recommended**: Define baseline window, then 2-week measurement window

**Effort**: Low | **Priority**: High (needed for roadmap compliance)

---

## IMPLEMENTATION ROADMAP

### Phase 1: Critical Fixes (Weeks 1-2)
1. **Gap 1**: Metrics scheduler + snapshot storage
2. **Gap 2**: Eval job model + service + API
3. **Gap 4**: Baseline recording integration

### Phase 2: Integration & Testing (Week 3)
4. **Gap 3**: Eval promotion gating logic
5. Full end-to-end testing of eval workflow
6. Baseline metrics collection begins

### Phase 3: Polish & Measurement (Weeks 4-6)
7. Advanced executor backends (Gap 5) - **optional**
8. Run formal measurement windows
9. Collect evidence for roadmap sign-off

---

## DETAILED IMPLEMENTATION GUIDANCE

### Section 1: PROJECT STRUCTURE OVERVIEW

Current model relationships:
```
Run → RunDatasetLink → Dataset → DatasetVersion → DatasetQualityReport
Run → RunEnvironmentLink → EnvironmentProfile → EnvironmentProfileVersion
Run → RunTemplateLink → TrainingTemplate
Run → RunEvent (for telemetry)
Run → RunAnnotation (for collaboration)
Run → Artifact (output tracking)
Run → DecisionLogEntry (for diagnostics)
```

**What we're adding:**
```
Run → EvalJob (one-to-one, created after run success)
EvalJob → EvalResult (one or more eval result records)
EvalJob → Artifact (for eval outputs)
Run → PromotionGate (policy enforcement)
MetricsSnapshot (periodic aggregation records)
```

---

### Section 2: GAP 1 - Automated Metrics Collection

#### Step 1: Create Metrics Snapshot Model

Location: `apps/api/trainrail_api/models/metrics_snapshot.py`

```python
from datetime import datetime
from sqlmodel import SQLModel, Field, Column, DateTime
from typing import Optional
from enum import Enum

class WindowType(str, Enum):
    BASELINE = "baseline"
    MEASUREMENT = "measurement"

class MetricsSnapshot(SQLModel, table=True):
    """Periodic snapshot of KPI metrics."""
    
    __tablename__ = "metrics_snapshots"
    
    id: Optional[int] = Field(default=None, primary_key=True)
    
    # Timestamp and window info
    snapshot_datetime: datetime = Field(
        default_factory=datetime.utcnow,
        sa_column=Column(DateTime, index=True)
    )
    window_type: WindowType = Field(default=WindowType.MEASUREMENT)
    window_start: datetime = Field(sa_column=Column(DateTime))
    window_end: datetime = Field(sa_column=Column(DateTime))
    
    # Milestone 1: DatasetOps
    m1_total_runs: int = Field(default=0)
    m1_dataset_linked_runs: int = Field(default=0)
    m1_dataset_linked_pct: float = Field(default=0.0)
    m1_reproducibility_audit_pass_rate: float = Field(default=0.0)
    m1_dataset_failure_diagnosis_time_reduction_pct: float = Field(default=0.0)
    
    # Milestone 2: Environment Layer
    m2_total_runs: int = Field(default=0)
    m2_validated_environment_runs: int = Field(default=0)
    m2_validated_environment_pct: float = Field(default=0.0)
    m2_environment_setup_time_minutes: float = Field(default=0.0)
    m2_mismatch_incident_reduction_pct: float = Field(default=0.0)
    
    # Milestone 3: Training Abstraction
    m3_total_runs: int = Field(default=0)
    m3_template_count: int = Field(default=0)
    m3_success_rate_improvement_pct: float = Field(default=0.0)
    m3_mttd_reduction_pct: float = Field(default=0.0)
    
    # Vision-Aligned Features
    track_a_recipe_adoption_pct: float = Field(default=0.0)
    track_a_config_failure_reduction_pct: float = Field(default=0.0)
    track_b_environment_abstraction_pct: float = Field(default=0.0)
    track_b_unified_api_exception_reduction_pct: float = Field(default=0.0)
    track_c_eval_default_pct: float = Field(default=0.0)
    track_c_mttd_reduction_pct: float = Field(default=0.0)
    track_d_budget_overrun_reduction_pct: float = Field(default=0.0)
    track_d_team_workspace_adoption_pct: float = Field(default=0.0)
    
    # Overall
    overall_success_rate: float = Field(default=0.0)
    template_breakdown: dict = Field(default_factory=dict)  # e.g., {"sft": 2, "dpo": 3}
    failure_class_breakdown: dict = Field(default_factory=dict)
    top_failure_class: Optional[str] = None
    
    created_at: datetime = Field(default_factory=datetime.utcnow, sa_column=Column(DateTime, index=True))
    
    def __repr__(self) -> str:
        return f"MetricsSnapshot(window={self.window_type.value}, start={self.window_start})"
```

#### Step 2: Create Metrics Scheduler Service

Location: `apps/api/trainrail_api/services/metrics_scheduler.py`

```python
from datetime import datetime, timedelta
from typing import Optional, Dict, Tuple
from sqlmodel import Session, select, and_
from .lineage_service import LineageService
from .failure_classifier import FailureClassifier
from ..models import (
    MetricsSnapshot, Run, RunStatus, RunEvent, WindowType,
    RunEnvironmentLink, RunDatasetLink, Artifact
)
from ..db import get_session

class MetricsScheduler:
    """Calculates and stores periodic KPI snapshots."""
    
    def __init__(self, session: Session):
        self.session = session
        self.lineage_service = LineageService(session)
        self.failure_classifier = FailureClassifier()
    
    def collect_daily_snapshot(self) -> MetricsSnapshot:
        """Collect metrics for the most recent day."""
        end_time = datetime.utcnow()
        start_time = end_time - timedelta(days=1)
        
        return self.create_snapshot(start_time, end_time, WindowType.MEASUREMENT)
    
    def collect_weekly_snapshot(self) -> MetricsSnapshot:
        """Collect metrics for the most recent week."""
        end_time = datetime.utcnow()
        start_time = end_time - timedelta(days=7)
        
        return self.create_snapshot(start_time, end_time, WindowType.MEASUREMENT)
    
    def create_baseline_snapshot(self, window_days: int = 7) -> MetricsSnapshot:
        """Create a baseline snapshot (must be called before measurement phase)."""
        end_time = datetime.utcnow()
        start_time = end_time - timedelta(days=window_days)
        
        return self.create_snapshot(start_time, end_time, WindowType.BASELINE)
    
    def create_snapshot(
        self,
        window_start: datetime,
        window_end: datetime,
        window_type: WindowType
    ) -> MetricsSnapshot:
        """Core snapshot calculation logic."""
        
        # Get all runs in window
        runs_query = select(Run).where(
            and_(
                Run.created_at >= window_start,
                Run.created_at <= window_end
            )
        )
        runs = self.session.exec(runs_query).all()
        
        if not runs:
            return MetricsSnapshot(
                window_type=window_type,
                window_start=window_start,
                window_end=window_end
            )
        
        # Milestone 1: DatasetOps
        m1_stats = self._calculate_m1_metrics(runs)
        
        # Milestone 2: Environment Layer
        m2_stats = self._calculate_m2_metrics(runs)
        
        # Milestone 3: Training Abstraction
        m3_stats = self._calculate_m3_metrics(runs)
        
        # Vision-Aligned Features
        vision_stats = self._calculate_vision_metrics(runs)
        
        # Overall metrics
        success_rate = len([r for r in runs if r.status == RunStatus.SUCCESS]) / len(runs)
        template_breakdown = self._calculate_template_breakdown(runs)
        failure_breakdown = self._calculate_failure_breakdown(runs)
        
        snapshot = MetricsSnapshot(
            window_type=window_type,
            window_start=window_start,
            window_end=window_end,
            **m1_stats,
            **m2_stats,
            **m3_stats,
            **vision_stats,
            overall_success_rate=success_rate,
            template_breakdown=template_breakdown,
            failure_class_breakdown=failure_breakdown,
            top_failure_class=next(iter(failure_breakdown), None) if failure_breakdown else None
        )
        
        self.session.add(snapshot)
        self.session.commit()
        
        return snapshot
    
    def _calculate_m1_metrics(self, runs: list) -> Dict:
        """Calculate Milestone 1 (DatasetOps) metrics."""
        dataset_linked = len([
            r for r in runs
            if self.session.exec(
                select(RunDatasetLink).where(RunDatasetLink.run_id == r.id)
            ).first()
        ])
        
        return {
            "m1_total_runs": len(runs),
            "m1_dataset_linked_runs": dataset_linked,
            "m1_dataset_linked_pct": (dataset_linked / len(runs)) if runs else 0.0,
        }
    
    def _calculate_m2_metrics(self, runs: list) -> Dict:
        """Calculate Milestone 2 (Environment Layer) metrics."""
        env_linked = len([
            r for r in runs
            if self.session.exec(
                select(RunEnvironmentLink).where(RunEnvironmentLink.run_id == r.id)
            ).first()
        ])
        
        return {
            "m2_total_runs": len(runs),
            "m2_validated_environment_runs": env_linked,
            "m2_validated_environment_pct": (env_linked / len(runs)) if runs else 0.0,
        }
    
    def _calculate_m3_metrics(self, runs: list) -> Dict:
        """Calculate Milestone 3 (Training Abstraction) metrics."""
        templated_runs = len([r for r in runs if r.template_id is not None])
        
        return {
            "m3_total_runs": len(runs),
            "m3_template_count": len(set(r.template_id for r in runs if r.template_id)),
            "m3_success_rate_improvement_pct": 0.0,  # Requires baseline comparison
        }
    
    def _calculate_vision_metrics(self, runs: list) -> Dict:
        """Calculate Vision-Aligned Feature metrics."""
        eval_runs = len([r for r in runs if r.eval_job_id is not None])
        
        return {
            "track_a_recipe_adoption_pct": 0.0,  # Requires custom tracking
            "track_a_config_failure_reduction_pct": 0.0,
            "track_b_environment_abstraction_pct": 0.0,
            "track_b_unified_api_exception_reduction_pct": 0.0,
            "track_c_eval_default_pct": (eval_runs / len(runs)) if runs else 0.0,
            "track_c_mttd_reduction_pct": 0.0,  # Requires before/after data
            "track_d_budget_overrun_reduction_pct": 0.0,
            "track_d_team_workspace_adoption_pct": 0.0,
        }
    
    def _calculate_template_breakdown(self, runs: list) -> Dict[str, int]:
        """Count runs by template type."""
        breakdown = {}
        for run in runs:
            if run.template_type:
                breakdown[run.template_type] = breakdown.get(run.template_type, 0) + 1
            else:
                breakdown["untemplated"] = breakdown.get("untemplated", 0) + 1
        return breakdown
    
    def _calculate_failure_breakdown(self, runs: list) -> Dict[str, int]:
        """Count runs by failure class."""
        breakdown = {}
        for run in runs:
            if run.status == RunStatus.FAILED:
                events = self.session.exec(
                    select(RunEvent).where(RunEvent.run_id == run.id)
                ).all()
                for event in events:
                    if hasattr(event, 'failure_class') and event.failure_class:
                        breakdown[event.failure_class] = breakdown.get(event.failure_class, 0) + 1
        return breakdown
```

#### Step 3: Integrate into API

Location: `apps/api/trainrail_api/routers/metrics.py` (add to existing file)

```python
@router.get("/metrics/snapshots")
async def list_metrics_snapshots(
    session: Session = Depends(get_session),
    window_type: Optional[WindowType] = None,
    limit: int = Query(100, le=500),
    offset: int = Query(0, ge=0)
) -> List[MetricsSnapshot]:
    """List historical metrics snapshots."""
    query = select(MetricsSnapshot)
    
    if window_type:
        query = query.where(MetricsSnapshot.window_type == window_type)
    
    query = query.order_by(MetricsSnapshot.snapshot_datetime.desc()).limit(limit).offset(offset)
    return session.exec(query).all()

@router.post("/metrics/create-snapshot")
async def create_snapshot_manual(
    window_days: int = Query(7, ge=1, le=90),
    window_type: WindowType = Query(WindowType.MEASUREMENT),
    session: Session = Depends(get_session)
) -> MetricsSnapshot:
    """Manually trigger snapshot creation."""
    scheduler = MetricsScheduler(session)
    
    end_time = datetime.utcnow()
    start_time = end_time - timedelta(days=window_days)
    
    return scheduler.create_snapshot(start_time, end_time, window_type)

@router.post("/metrics/create-baseline")
async def create_baseline(
    window_days: int = Query(7, ge=1, le=14),
    session: Session = Depends(get_session)
) -> MetricsSnapshot:
    """Create a baseline snapshot before measurement phase."""
    scheduler = MetricsScheduler(session)
    return scheduler.create_baseline_snapshot(window_days)

@router.get("/metrics/latest-snapshot")
async def get_latest_snapshot(
    session: Session = Depends(get_session)
) -> Optional[MetricsSnapshot]:
    """Get the most recent metrics snapshot."""
    query = select(MetricsSnapshot).order_by(MetricsSnapshot.snapshot_datetime.desc()).limit(1)
    return session.exec(query).first()
```

---

### Section 3: GAP 2 - Evaluation-as-Default Feature

#### Step 1: Create Eval Job Model

Location: `apps/api/trainrail_api/models/eval_job.py`

```python
from datetime import datetime
from sqlmodel import SQLModel, Field, Column, DateTime, ForeignKey
from typing import Optional
from enum import Enum

class EvalStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"

class EvalJob(SQLModel, table=True):
    """Post-run evaluation job."""
    
    __tablename__ = "eval_jobs"
    
    id: Optional[int] = Field(default=None, primary_key=True)
    
    # Relationship to run
    run_id: int = Field(foreign_key="run.id", index=True)
    
    # Status tracking
    status: EvalStatus = Field(default=EvalStatus.PENDING, index=True)
    
    # Evaluation config
    eval_template_type: str = Field(default="default")  # e.g., "summarization", "classification"
    eval_config_json: dict = Field(default_factory=dict)
    
    eval_dataset_version_id: Optional[int] = Field(
        foreign_key="dataset_version.id"
    )
    
    # Results
    eval_results: dict = Field(default_factory=dict)  # e.g., {"accuracy": 0.92, "f1": 0.88}
    eval_metrics_json: dict = Field(default_factory=dict)  # Raw metrics output
    
    # Thresholds for gating
    threshold_config_json: dict = Field(default_factory=dict)  # e.g., {"min_accuracy": 0.90}
    thresholds_met: bool = Field(default=False)
    
    # Timestamps
    created_at: datetime = Field(default_factory=datetime.utcnow, sa_column=Column(DateTime, index=True))
    started_at: Optional[datetime] = Field(default=None, sa_column=Column(DateTime))
    completed_at: Optional[datetime] = Field(default=None, sa_column=Column(DateTime))
    
    # Failure info
    error_message: Optional[str] = None
    
    def __repr__(self) -> str:
        return f"EvalJob(run_id={self.run_id}, status={self.status.value})"

class EvalResult(SQLModel, table=True):
    """Individual evaluation result (one eval job can produce multiple results)."""
    
    __tablename__ = "eval_results"
    
    id: Optional[int] = Field(default=None, primary_key=True)
    
    eval_job_id: int = Field(foreign_key="eval_job.id", index=True)
    
    # Result details
    metric_name: str = Field(index=True)
    metric_value: float
    metric_unit: str = Field(default="")  # e.g., "accuracy", "tokens", "seconds"
    
    created_at: datetime = Field(default_factory=datetime.utcnow, sa_column=Column(DateTime))
```

#### Step 2: Update Run Model

Location: `apps/api/trainrail_api/models/run.py` (add these fields)

```python
class Run(SQLModel, table=True):
    # ... existing fields ...
    
    # NEW: Eval job linkage
    eval_job_id: Optional[int] = Field(default=None, foreign_key="eval_job.id")
    
    # NEW: Promotion gating
    promotion_blocked: bool = Field(default=False, index=True)
    promotion_blocked_reason: Optional[str] = None
```

#### Step 3: Create Eval Service

Location: `apps/api/trainrail_api/services/eval_service.py`

```python
from datetime import datetime
from typing import Dict, Optional, Tuple
from sqlmodel import Session, select
from ..models import (
    Run, RunStatus, EvalJob, EvalStatus, EvalResult,
    DatasetVersion
)

class EvalService:
    """Manages evaluation job lifecycle."""
    
    def __init__(self, session: Session):
        self.session = session
    
    def create_eval_job(
        self,
        run_id: int,
        eval_template_type: str = "default",
        eval_config: Optional[Dict] = None,
        eval_dataset_version_id: Optional[int] = None,
        threshold_config: Optional[Dict] = None
    ) -> EvalJob:
        """Create evaluation job for successful run."""
        
        # Verify run succeeded
        run = self.session.get(Run, run_id)
        if not run:
            raise ValueError(f"Run {run_id} not found")
        
        if run.status != RunStatus.SUCCESS:
            raise ValueError(f"Can only evaluate successful runs; run status is {run.status.value}")
        
        # Create eval job
        eval_job = EvalJob(
            run_id=run_id,
            eval_template_type=eval_template_type,
            eval_config_json=eval_config or {},
            eval_dataset_version_id=eval_dataset_version_id,
            threshold_config_json=threshold_config or {}
        )
        
        self.session.add(eval_job)
        self.session.commit()
        self.session.refresh(eval_job)
        
        # Link eval job to run
        run.eval_job_id = eval_job.id
        self.session.add(run)
        self.session.commit()
        
        return eval_job
    
    def update_eval_job_status(
        self,
        eval_job_id: int,
        status: EvalStatus,
        results: Optional[Dict] = None,
        error_message: Optional[str] = None
    ) -> EvalJob:
        """Update eval job with results."""
        
        eval_job = self.session.get(EvalJob, eval_job_id)
        if not eval_job:
            raise ValueError(f"EvalJob {eval_job_id} not found")
        
        eval_job.status = status
        
        if status == EvalStatus.RUNNING and not eval_job.started_at:
            eval_job.started_at = datetime.utcnow()
        
        if status in {EvalStatus.SUCCEEDED, EvalStatus.FAILED}:
            eval_job.completed_at = datetime.utcnow()
        
        if results:
            eval_job.eval_results = results
            eval_job.eval_metrics_json = results
        
        if error_message:
            eval_job.error_message = error_message
        
        self.session.add(eval_job)
        self.session.commit()
        self.session.refresh(eval_job)
        
        return eval_job
    
    def check_thresholds(self, eval_job_id: int) -> Tuple[bool, str]:
        """Check if eval results meet thresholds."""
        
        eval_job = self.session.get(EvalJob, eval_job_id)
        if not eval_job or eval_job.status != EvalStatus.SUCCEEDED:
            return False, "Eval job not completed successfully"
        
        if not eval_job.threshold_config_json:
            # No thresholds defined - pass by default
            eval_job.thresholds_met = True
            self.session.add(eval_job)
            self.session.commit()
            return True, "No thresholds defined"
        
        # Check each threshold
        results = eval_job.eval_results or {}
        unmet = []
        
        for metric_name, threshold_value in eval_job.threshold_config_json.items():
            actual_value = results.get(metric_name)
            
            if actual_value is None:
                unmet.append(f"{metric_name}: not found in results")
                continue
            
            if isinstance(threshold_value, dict):
                # Handle range thresholds: {"min": 0.8, "max": 1.0}
                if "min" in threshold_value and actual_value < threshold_value["min"]:
                    unmet.append(f"{metric_name}: {actual_value} < min {threshold_value['min']}")
                if "max" in threshold_value and actual_value > threshold_value["max"]:
                    unmet.append(f"{metric_name}: {actual_value} > max {threshold_value['max']}")
            else:
                # Simple threshold: value >= threshold
                if actual_value < threshold_value:
                    unmet.append(f"{metric_name}: {actual_value} < {threshold_value}")
        
        thresholds_met = len(unmet) == 0
        eval_job.thresholds_met = thresholds_met
        
        self.session.add(eval_job)
        self.session.commit()
        
        reason = "\n".join(unmet) if unmet else "All thresholds met"
        return thresholds_met, reason
    
    def get_eval_job(self, eval_job_id: int) -> Optional[EvalJob]:
        """Get eval job by ID."""
        return self.session.get(EvalJob, eval_job_id)
    
    def get_eval_job_for_run(self, run_id: int) -> Optional[EvalJob]:
        """Get eval job for a specific run."""
        query = select(EvalJob).where(EvalJob.run_id == run_id)
        return self.session.exec(query).first()
    
    def add_eval_result(
        self,
        eval_job_id: int,
        metric_name: str,
        metric_value: float,
        metric_unit: str = ""
    ) -> EvalResult:
        """Record individual eval result."""
        
        eval_result = EvalResult(
            eval_job_id=eval_job_id,
            metric_name=metric_name,
            metric_value=metric_value,
            metric_unit=metric_unit
        )
        
        self.session.add(eval_result)
        self.session.commit()
        self.session.refresh(eval_result)
        
        return eval_result
```

#### Step 4: Create Eval API Endpoints

Location: `apps/api/trainrail_api/routers/eval_jobs.py`

```python
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlmodel import Session
from typing import List, Optional
from ..db import get_session
from ..models import EvalJob, EvalStatus, Run
from ..services.eval_service import EvalService
from pydantic import BaseModel

router = APIRouter(prefix="/eval-jobs", tags=["eval_jobs"])

class EvalJobCreate(BaseModel):
    run_id: int
    eval_template_type: str = "default"
    eval_config: Optional[dict] = None
    eval_dataset_version_id: Optional[int] = None
    threshold_config: Optional[dict] = None

class EvalJobUpdate(BaseModel):
    status: EvalStatus
    results: Optional[dict] = None
    error_message: Optional[str] = None

@router.post("", response_model=EvalJob)
async def create_eval_job(
    payload: EvalJobCreate,
    session: Session = Depends(get_session)
):
    """Create evaluation job for a successful run."""
    service = EvalService(session)
    try:
        return service.create_eval_job(
            payload.run_id,
            payload.eval_template_type,
            payload.eval_config,
            payload.eval_dataset_version_id,
            payload.threshold_config
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/{eval_job_id}", response_model=EvalJob)
async def get_eval_job(
    eval_job_id: int,
    session: Session = Depends(get_session)
):
    """Get eval job details."""
    service = EvalService(session)
    job = service.get_eval_job(eval_job_id)
    if not job:
        raise HTTPException(status_code=404, detail="EvalJob not found")
    return job

@router.get("/run/{run_id}", response_model=Optional[EvalJob])
async def get_eval_job_for_run(
    run_id: int,
    session: Session = Depends(get_session)
):
    """Get eval job for a specific run."""
    service = EvalService(session)
    return service.get_eval_job_for_run(run_id)

@router.patch("/{eval_job_id}", response_model=EvalJob)
async def update_eval_job(
    eval_job_id: int,
    payload: EvalJobUpdate,
    session: Session = Depends(get_session)
):
    """Update eval job status and results."""
    service = EvalService(session)
    try:
        return service.update_eval_job_status(
            eval_job_id,
            payload.status,
            payload.results,
            payload.error_message
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))

@router.post("/{eval_job_id}/check-thresholds")
async def check_eval_thresholds(
    eval_job_id: int,
    session: Session = Depends(get_session)
):
    """Check if eval job results meet thresholds."""
    service = EvalService(session)
    met, reason = service.check_thresholds(eval_job_id)
    return {
        "thresholds_met": met,
        "reason": reason,
        "eval_job_id": eval_job_id
    }

@router.list_model(List[EvalJob])
async def list_eval_jobs(
    status: Optional[EvalStatus] = None,
    session: Session = Depends(get_session),
    limit: int = Query(100, le=500),
    offset: int = Query(0, ge=0)
):
    """List eval jobs with filtering."""
    from sqlmodel import select
    
    query = select(EvalJob)
    
    if status:
        query = query.where(EvalJob.status == status)
    
    query = query.order_by(EvalJob.created_at.desc()).limit(limit).offset(offset)
    return session.exec(query).all()
```

#### Step 5: Integrate Eval Job Dispatch in Worker

Location: `apps/worker/trainrail_worker/main.py` (add to process_run function)

```python
async def process_run(run_id: int):
    """Process training run with eval job dispatch."""
    
    session = SessionLocal()
    try:
        run = session.get(Run, run_id)
        
        # ... existing training logic ...
        
        # After successful training completion
        if run.status == RunStatus.SUCCESS:
            # Dispatch eval job
            from trainrail_api.services.eval_service import EvalService
            
            eval_service = EvalService(session)
            
            # Determine eval config from template
            eval_config = _get_eval_config_for_template(run.template_type)
            
            eval_job = eval_service.create_eval_job(
                run_id=run.id,
                eval_template_type=run.template_type or "default",
                eval_config=eval_config,
                threshold_config=_get_eval_thresholds(run.template_type)
            )
            
            # Queue eval execution (next section)
            await queue_eval_job(eval_job.id)
            
            logger.info(f"Eval job {eval_job.id} created for run {run_id}")
    
    finally:
        session.close()

def _get_eval_config_for_template(template_type: Optional[str]) -> dict:
    """Get default eval config for template type."""
    configs = {
        "sft": {
            "metric_types": ["perplexity", "bleu", "rouge"],
            "test_set_ratio": 0.1
        },
        "dpo": {
            "metric_types": ["chosen_reward", "rejected_reward", "reward_margin"],
            "test_set_ratio": 0.05
        },
        "preference_optimization": {
            "metric_types": ["win_rate", "coherence", "safety"],
            "test_set_ratio": 0.1
        }
    }
    return configs.get(template_type, configs["sft"])

def _get_eval_thresholds(template_type: Optional[str]) -> dict:
    """Get gating thresholds for template type."""
    thresholds = {
        "sft": {
            "perplexity": {"max": 15.0},
            "bleu": {"min": 0.25}
        },
        "dpo": {
            "reward_margin": {"min": 0.5},
            "chosen_reward": {"min": -1.0}
        },
        "preference_optimization": {
            "win_rate": {"min": 0.55},
            "coherence": {"min": 0.80}
        }
    }
    return thresholds.get(template_type, {})
```

---

### Section 4: GAP 3 - Eval Promotion Gating

#### Implement Promotion Gate Logic

Location: `apps/api/trainrail_api/services/business_usability_service.py` (add this method)

```python
def gate_run_promotion(self, run_id: int) -> Tuple[bool, str]:
    """Check if run can be promoted based on eval results."""
    
    session = SessionLocal()
    try:
        from .eval_service import EvalService
        
        run = session.get(Run, run_id)
        if not run:
            return False, "Run not found"
        
        # If no eval job, cannot promote
        if not run.eval_job_id:
            return False, "No evaluation has been performed"
        
        # Check eval thresholds
        eval_service = EvalService(session)
        eval_job = eval_service.get_eval_job(run.eval_job_id)
        
        if not eval_job:
            return False, "Evaluation job not found"
        
        if eval_job.status != EvalStatus.SUCCEEDED:
            return False, f"Evaluation has not completed; status={eval_job.status.value}"
        
        # Check if thresholds are met
        thresholds_met, reason = eval_service.check_thresholds(run.eval_job_id)
        
        if not thresholds_met:
            run.promotion_blocked = True
            run.promotion_blocked_reason = f"Eval thresholds not met:\n{reason}"
            session.add(run)
            session.commit()
            return False, run.promotion_blocked_reason
        
        # Thresholds met - allow promotion
        run.promotion_blocked = False
        run.promotion_blocked_reason = None
        session.add(run)
        session.commit()
        
        return True, "Run evaluation passed; promotion enabled"
    
    finally:
        session.close()
```

#### Add Promotion Gate Endpoint

Location: `apps/api/trainrail_api/routers/runs.py` (add to existing router)

```python
@router.post("/{run_id}/check-promotion-readiness")
async def check_promotion_readiness(
    run_id: int,
    session: Session = Depends(get_session)
):
    """Check if run can be promoted (eval gates, approvals, etc)."""
    
    run = session.get(Run, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    
    checks = {
        "eval_passed": True,
        "approval_granted": True,
        "cost_within_budget": True,
        "all_gates_passed": True
    }
    
    reasons = []
    
    # Check eval gate
    if run.promotion_blocked:
        checks["eval_passed"] = False
        reasons.append(f"Eval gate: {run.promotion_blocked_reason}")
    
    # Check approval gate
    approval_gates = session.exec(
        select(RunApprovalGate).where(RunApprovalGate.run_id == run_id)
    ).all()
    
    if approval_gates:
        pending_approvals = [g for g in approval_gates if not g.approved]
        if pending_approvals:
            checks["approval_granted"] = False
            reasons.append(f"Pending approvals: {len(pending_approvals)}")
    
    checks["all_gates_passed"] = all(checks.values())
    
    return {
        "run_id": run_id,
        "checks": checks,
        "ready_for_promotion": checks["all_gates_passed"],
        "blockers": reasons
    }
```

---

### Section 5: GAP 4 - Baseline Recording

Add to `scripts/weekly_kpi_snapshot.py`:

```python
import argparse
from datetime import datetime
from sqlmodel import Session
from trainrail_api.services.metrics_scheduler import MetricsScheduler
from trainrail_api.db import engine

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--phase",
        choices=["baseline", "measurement"],
        default="measurement",
        help="Whether to create baseline or measurement snapshot"
    )
    parser.add_argument(
        "--window-days",
        type=int,
        default=7,
        help="Size of measurement window in days"
    )
    
    args = parser.parse_args()
    
    with Session(engine) as session:
        scheduler = MetricsScheduler(session)
        
        if args.phase == "baseline":
            print(f"Creating BASELINE snapshot ({args.window_days} day window)...")
            snapshot = scheduler.create_baseline_snapshot(args.window_days)
            print(f"✓ Baseline created: {snapshot.id}")
            print(f"  Window: {snapshot.window_start} → {snapshot.window_end}")
            print(f"  M1 Dataset-linked: {snapshot.m1_dataset_linked_pct*100:.1f}%")
            print(f"  M2 Environment adoption: {snapshot.m2_validated_environment_pct*100:.1f}%")
            print(f"  Overall success rate: {snapshot.overall_success_rate*100:.1f}%")
        else:
            print(f"Creating MEASUREMENT snapshot ({args.window_days} day window)...")
            snapshot = scheduler.collect_weekly_snapshot() if args.window_days == 7 else \
                       scheduler.create_snapshot(
                           datetime.utcnow() - timedelta(days=args.window_days),
                           datetime.utcnow(),
                           WindowType.MEASUREMENT
                       )
            print(f"✓ Measurement snapshot created: {snapshot.id}")
            # ... print results ...

if __name__ == "__main__":
    main()
```

Usage:
```bash
# First: Create baseline
python scripts/weekly_kpi_snapshot.py --phase baseline --window-days 7

# Then: After 2 weeks, create measurement snapshot
python scripts/weekly_kpi_snapshot.py --phase measurement --window-days 14
```

---

## IMPLEMENTATION TIMELINE

| Phase | Week | Activities | Deliverable |
|-------|------|----------|-------------|
| **1: Critical Fixes** | W1 | Implement Gaps 1-3 code | metrics_scheduler.py, eval_service.py, eval_jobs.py |
|  | W2 | Integration + testing | Eval job dispatch working end-to-end |
| **2: Validation** | W3 | Create baseline snapshot | Baseline metrics recorded |
| **3: Measurement** | W4-5 | Run 2-week measurement | Measurement data collected |
| **4: Compliance** | W6 | Sign off all metrics | Phase 2 compliance achieved |

---

## SUCCESS CRITERIA

- [ ] All Gap 1 metrics collected daily/weekly
- [ ] All Gap 2 eval jobs dispatched after successful runs
- [ ] All Gap 3 promotion gates enforced
- [ ] All Gap 4 baseline snapshots recorded
- [ ] 2-week measurement window completed
- [ ] All 13 roadmap metrics can be calculated and reported
- [ ] Phase compliance matrix updated with actual numbers
- [ ] Zero production failures related to gaps

---

## ROLLBACK PLAN

If issues occur during implementation:

1. **Gap 1** (Metrics): Can be disabled; old scripts still work
2. **Gap 2** (Eval): Can be disabled; runs process without eval
3. **Gap 3** (Gating): Can be disabled; promotion allowed without eval
4. **Gap 4** (Baseline): Can be recreated; no state corruption

All changes are backward-compatible and additive.

