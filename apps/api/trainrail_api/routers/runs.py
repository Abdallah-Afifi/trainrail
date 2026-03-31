from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session

from trainrail_api.db import get_session
from trainrail_api.schemas.runs import (
    RunCreateRequest,
    RunPrecheckRequest,
    RunPrecheckResponse,
    RunResponse,
    RunStatusResponse,
)
from trainrail_api.security import require_api_key
from trainrail_api.services.precheck_service import PrecheckService
from trainrail_api.services.runs_service import create_run, get_run, get_run_events

router = APIRouter(prefix="/runs", tags=["runs"], dependencies=[Depends(require_api_key)])
precheck_service = PrecheckService()


@router.post("/precheck", response_model=RunPrecheckResponse)
def precheck_run_endpoint(payload: RunPrecheckRequest) -> RunPrecheckResponse:
    """
    Precheck a run configuration before launching.
    
    Validates:
    - Template × trainer × executor compatibility
    - Required config keys
    - Resource constraints
    
    Returns detailed feedback with errors, warnings, and suggested fixes.
    """
    return precheck_service.precheck(payload)


@router.post("", response_model=RunResponse)
def create_run_endpoint(payload: RunCreateRequest, session: Session = Depends(get_session)) -> RunResponse:
    try:
        return create_run(session, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/{run_id}", response_model=RunStatusResponse)
def get_run_endpoint(run_id: str, session: Session = Depends(get_session)) -> RunStatusResponse:
    run = get_run(session, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    return run


@router.get("/{run_id}/events")
def get_run_events_endpoint(run_id: str, session: Session = Depends(get_session)) -> list[dict]:
    events = get_run_events(session, run_id)
    if events is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return events
