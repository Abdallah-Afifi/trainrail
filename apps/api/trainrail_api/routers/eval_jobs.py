"""API endpoints for evaluation job management."""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlmodel import Session, select
from typing import List, Optional
import logging

from ..db import get_session
from ..models import EvalJob, EvalStatus
from ..security import require_api_key
from ..services.eval_service import EvalService
from pydantic import BaseModel


logger = logging.getLogger(__name__)
router = APIRouter(
    prefix="/eval-jobs",
    tags=["eval_jobs"],
    dependencies=[Depends(require_api_key)],
)


class EvalJobCreate(BaseModel):
    """Create eval job request."""
    run_id: str
    eval_template_type: str = "default"
    eval_config: Optional[dict] = None
    eval_dataset_version_id: Optional[str] = None
    threshold_config: Optional[dict] = None


class EvalJobUpdate(BaseModel):
    """Update eval job request."""
    status: EvalStatus
    results: Optional[dict] = None
    error_message: Optional[str] = None


class EvalJobResponse(BaseModel):
    """Evaluation job response."""
    id: int
    run_id: str
    status: EvalStatus
    eval_template_type: str
    thresholds_met: bool
    eval_results: dict
    
    class Config:
        from_attributes = True


@router.post("", response_model=EvalJobResponse)
async def create_eval_job(
    payload: EvalJobCreate,
    session: Session = Depends(get_session),
):
    """Create evaluation job for a successful run.
    
    POST /eval-jobs
    
    Args:
        payload: Eval job creation parameters
        session: Database session
        
    Returns:
        Created EvalJob
        
    Raises:
        HTTPException: 400 if run not found or not successful
    """
    service = EvalService(session)
    try:
        return service.create_eval_job(
            payload.run_id,
            payload.eval_template_type,
            payload.eval_config,
            payload.eval_dataset_version_id,
            payload.threshold_config,
        )
    except ValueError as e:
        logger.error(f"Failed to create eval job: {e}")
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{eval_job_id}", response_model=EvalJobResponse)
async def get_eval_job(
    eval_job_id: int,
    session: Session = Depends(get_session),
):
    """Get eval job details.
    
    GET /eval-jobs/{eval_job_id}
    """
    service = EvalService(session)
    job = service.get_eval_job(eval_job_id)
    if not job:
        raise HTTPException(status_code=404, detail="EvalJob not found")
    return job


@router.get("/run/{run_id}", response_model=Optional[EvalJobResponse])
async def get_eval_job_for_run(
    run_id: str,
    session: Session = Depends(get_session),
):
    """Get eval job for a specific run.
    
    GET /eval-jobs/run/{run_id}
    """
    service = EvalService(session)
    return service.get_eval_job_for_run(run_id)


@router.patch("/{eval_job_id}", response_model=EvalJobResponse)
async def update_eval_job(
    eval_job_id: int,
    payload: EvalJobUpdate,
    session: Session = Depends(get_session),
):
    """Update eval job status and results.
    
    PATCH /eval-jobs/{eval_job_id}
    """
    service = EvalService(session)
    try:
        return service.update_eval_job_status(
            eval_job_id,
            payload.status,
            payload.results,
            payload.error_message,
        )
    except ValueError as e:
        logger.error(f"Failed to update eval job: {e}")
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/{eval_job_id}/check-thresholds")
async def check_eval_thresholds(
    eval_job_id: int,
    session: Session = Depends(get_session),
):
    """Check if eval job results meet thresholds.
    
    POST /eval-jobs/{eval_job_id}/check-thresholds
    
    This gates whether the run can be promoted based on eval results.
    """
    service = EvalService(session)
    met, reason = service.check_thresholds(eval_job_id)
    return {
        "eval_job_id": eval_job_id,
        "thresholds_met": met,
        "reason": reason,
    }


@router.get("", response_model=List[EvalJobResponse])
async def list_eval_jobs(
    status: Optional[EvalStatus] = None,
    run_id: Optional[str] = None,
    session: Session = Depends(get_session),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    """List eval jobs with optional filtering.
    
    GET /eval-jobs?status=running&limit=50&offset=0
    """
    query = select(EvalJob)
    
    if status:
        query = query.where(EvalJob.status == status)
    
    if run_id:
        query = query.where(EvalJob.run_id == run_id)
    
    query = (
        query.order_by(EvalJob.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    
    return session.exec(query).all()
