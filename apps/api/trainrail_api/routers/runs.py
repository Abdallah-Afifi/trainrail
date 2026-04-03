from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session

from trainrail_api.db import get_session
from trainrail_api.schemas.runs import (
    QuickLaunchRequest,
    QuickLaunchResponse,
    RunCloneRequest,
    RunCloneResponse,
    RunComparisonResponse,
    RunConfigRecommendationRequest,
    RunConfigRecommendationResponse,
    RunCreateRequest,
    RunDiagnosisResponse,
    RunDryValidationRequest,
    RunDryValidationResponse,
    RunPromoteResponse,
    RunResponse,
    RunStatusResponse,
)
from trainrail_api.security import require_api_key
from trainrail_api.services.runs_service import (
    clone_run,
    compare_runs,
    create_run,
    diagnose_run_failure,
    dry_validate_run,
    get_run,
    get_run_events,
    promote_run,
    quick_launch_run,
    recommend_run_config,
)

router = APIRouter(prefix="/runs", tags=["runs"], dependencies=[Depends(require_api_key)])


@router.post("", response_model=RunResponse)
def create_run_endpoint(payload: RunCreateRequest, session: Session = Depends(get_session)) -> RunResponse:
    try:
        return create_run(session, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/compare", response_model=RunComparisonResponse)
def compare_runs_endpoint(ids: str, session: Session = Depends(get_session)) -> RunComparisonResponse:
    run_ids = [part.strip() for part in ids.split(",") if part.strip()]
    try:
        return compare_runs(session, run_ids)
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


@router.get("/{run_id}/diagnose", response_model=RunDiagnosisResponse)
def diagnose_run_endpoint(run_id: str, session: Session = Depends(get_session)) -> RunDiagnosisResponse:
    diagnosis = diagnose_run_failure(session, run_id)
    if not diagnosis:
        raise HTTPException(status_code=404, detail="Run not found")
    return diagnosis


@router.post("/{run_id}/clone", response_model=RunCloneResponse)
def clone_run_endpoint(
    run_id: str,
    payload: RunCloneRequest,
    session: Session = Depends(get_session),
) -> RunCloneResponse:
    try:
        return clone_run(session, run_id, payload)
    except ValueError as exc:
        if str(exc) == "Source run not found":
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/{run_id}/promote", response_model=RunPromoteResponse)
def promote_run_endpoint(run_id: str, session: Session = Depends(get_session)) -> RunPromoteResponse:
    try:
        return promote_run(session, run_id)
    except ValueError as exc:
        if str(exc) == "Run not found":
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/recommend-config", response_model=RunConfigRecommendationResponse)
def recommend_config_endpoint(
    payload: RunConfigRecommendationRequest,
    session: Session = Depends(get_session),
) -> RunConfigRecommendationResponse:
    try:
        return recommend_run_config(session, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/dry-run-validation", response_model=RunDryValidationResponse)
def dry_run_validation_endpoint(
    payload: RunDryValidationRequest,
    session: Session = Depends(get_session),
) -> RunDryValidationResponse:
    return dry_validate_run(session, payload)


@router.post("/quick-launch", response_model=QuickLaunchResponse)
def quick_launch_endpoint(
    payload: QuickLaunchRequest,
    session: Session = Depends(get_session),
) -> QuickLaunchResponse:
    try:
        return quick_launch_run(session, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
