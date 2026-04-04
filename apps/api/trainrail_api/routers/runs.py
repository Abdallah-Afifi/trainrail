from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session

from trainrail_api.db import get_session
from trainrail_api.schemas.runs import (
    DecisionLogEntryResponse,
    QuickLaunchRequest,
    QuickLaunchResponse,
    RunPrecheckRequest,
    RunPrecheckResponse,
    RunAnnotationCreateRequest,
    RunAnnotationResponse,
    RunApproveRequest,
    RunApprovalDecisionRequest,
    RunApprovalGateRequest,
    RunApprovalGateResponse,
    RunBudgetPolicyResponse,
    RunBudgetPolicyUpsertRequest,
    RunCloneRequest,
    RunCloneResponse,
    RunComparisonResponse,
    RunConfigRecommendationRequest,
    RunConfigRecommendationResponse,
    RunEstimateRequest,
    RunEstimateResponse,
    RunGuardrailCheckRequest,
    RunGuardrailCheckResponse,
    RunStopLossRequest,
    RunStopLossResponse,
    RunCreateRequest,
    RunDiagnosisResponse,
    RunDryValidationRequest,
    RunDryValidationResponse,
    RunPromoteResponse,
    RunRejectRequest,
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
from trainrail_api.services.business_usability_service import (
    add_run_annotation,
    check_budget_guardrails,
    create_approval_gate,
    decide_approval_gate,
    estimate_run,
    list_decision_logs,
    list_run_annotations,
    stop_loss_run,
    upsert_budget_policy,
)
from trainrail_api.services.precheck_service import PrecheckService

router = APIRouter(prefix="/runs", tags=["runs"], dependencies=[Depends(require_api_key)])
precheck_service = PrecheckService()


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


@router.post("/precheck", response_model=RunPrecheckResponse)
def precheck_run_endpoint(payload: RunPrecheckRequest) -> RunPrecheckResponse:
    return precheck_service.precheck(payload)


@router.post("/quick-launch", response_model=QuickLaunchResponse)
def quick_launch_endpoint(
    payload: QuickLaunchRequest,
    session: Session = Depends(get_session),
) -> QuickLaunchResponse:
    try:
        return quick_launch_run(session, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/estimate", response_model=RunEstimateResponse)
def estimate_run_endpoint(
    payload: RunEstimateRequest,
    session: Session = Depends(get_session),
) -> RunEstimateResponse:
    try:
        return estimate_run(session, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/guardrail-check", response_model=RunGuardrailCheckResponse)
def run_guardrail_check_endpoint(
    payload: RunGuardrailCheckRequest,
    session: Session = Depends(get_session),
) -> RunGuardrailCheckResponse:
    try:
        return check_budget_guardrails(session, payload.estimate_request)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/budget-policy", response_model=RunBudgetPolicyResponse)
def upsert_budget_policy_endpoint(
    payload: RunBudgetPolicyUpsertRequest,
    session: Session = Depends(get_session),
) -> RunBudgetPolicyResponse:
    return upsert_budget_policy(session, payload)


@router.post("/{run_id}/stop-loss", response_model=RunStopLossResponse)
def stop_loss_run_endpoint(
    run_id: str,
    payload: RunStopLossRequest,
    session: Session = Depends(get_session),
) -> RunStopLossResponse:
    try:
        return stop_loss_run(session, run_id, payload)
    except ValueError as exc:
        if str(exc) == "Run not found":
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/{run_id}/approval-gate", response_model=RunApprovalGateResponse)
def create_approval_gate_endpoint(
    run_id: str,
    payload: RunApprovalGateRequest,
    session: Session = Depends(get_session),
) -> RunApprovalGateResponse:
    try:
        return create_approval_gate(session, run_id, payload)
    except ValueError as exc:
        if str(exc) == "Run not found":
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/{run_id}/approval-decision", response_model=RunApprovalGateResponse)
def decide_approval_gate_endpoint(
    run_id: str,
    payload: RunApprovalDecisionRequest,
    session: Session = Depends(get_session),
) -> RunApprovalGateResponse:
    try:
        return decide_approval_gate(session, run_id, payload)
    except ValueError as exc:
        if str(exc) == "Approval gate not found for run":
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/{run_id}/approve", response_model=RunApprovalGateResponse)
def approve_run_endpoint(
    run_id: str,
    payload: RunApproveRequest,
    session: Session = Depends(get_session),
) -> RunApprovalGateResponse:
    try:
        return decide_approval_gate(
            session,
            run_id,
            RunApprovalDecisionRequest(
                decision="approved",
                actor_role=payload.actor_role,
                comment=payload.comment,
            ),
        )
    except ValueError as exc:
        if str(exc) == "Approval gate not found for run":
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/{run_id}/reject", response_model=RunApprovalGateResponse)
def reject_run_endpoint(
    run_id: str,
    payload: RunRejectRequest,
    session: Session = Depends(get_session),
) -> RunApprovalGateResponse:
    try:
        return decide_approval_gate(
            session,
            run_id,
            RunApprovalDecisionRequest(
                decision="rejected",
                actor_role=payload.actor_role,
                comment=payload.comment,
            ),
        )
    except ValueError as exc:
        if str(exc) == "Approval gate not found for run":
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/{run_id}/annotations", response_model=RunAnnotationResponse)
def add_run_annotation_endpoint(
    run_id: str,
    payload: RunAnnotationCreateRequest,
    session: Session = Depends(get_session),
) -> RunAnnotationResponse:
    try:
        return add_run_annotation(session, run_id, payload)
    except ValueError as exc:
        if str(exc) == "Run not found":
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/{run_id}/annotations", response_model=list[RunAnnotationResponse])
def list_run_annotations_endpoint(
    run_id: str,
    session: Session = Depends(get_session),
) -> list[RunAnnotationResponse]:
    return list_run_annotations(session, run_id)


@router.get("/{run_id}/decision-log", response_model=list[DecisionLogEntryResponse])
def list_run_decision_log_endpoint(
    run_id: str,
    session: Session = Depends(get_session),
) -> list[DecisionLogEntryResponse]:
    return list_decision_logs(session, entity_type="run", entity_id=run_id)


@router.get("/{run_id}/promotion-readiness")
def check_promotion_readiness_endpoint(
    run_id: str,
    session: Session = Depends(get_session),
) -> dict:
    """Check if run can be promoted based on evaluation and approval gates.
    
    GET /runs/{run_id}/promotion-readiness
    
    Returns dict with:
    - ready_for_promotion: bool
    - checks: dict of individual gate results
    - blockers: list of reasons if not ready
    """
    from trainrail_api.services.business_usability_service import (
        check_run_promotion_readiness,
    )
    
    return check_run_promotion_readiness(session, run_id)
