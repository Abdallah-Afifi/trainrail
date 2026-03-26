from fastapi import APIRouter, HTTPException

from trainrail_api.schemas.runs import RunCreateRequest, RunResponse, RunStatusResponse
from trainrail_api.services.runs_service import create_run, get_run

router = APIRouter(prefix="/runs", tags=["runs"])


@router.post("", response_model=RunResponse)
def create_run_endpoint(payload: RunCreateRequest) -> RunResponse:
    return create_run(payload)


@router.get("/{run_id}", response_model=RunStatusResponse)
def get_run_endpoint(run_id: str) -> RunStatusResponse:
    run = get_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found")
    return run
