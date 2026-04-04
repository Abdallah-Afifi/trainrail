from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session

from trainrail_api.db import get_session
from trainrail_api.schemas.templates import (
    RunContractValidationRequest,
    RunContractValidationResponse,
    TemplatePromotionActionRequest,
    TemplatePromotionUpdateRequest,
    TrainingTemplateCreateRequest,
    TrainingTemplateResponse,
)
from trainrail_api.security import require_api_key
from trainrail_api.services.template_service import (
    create_training_template,
    deprecate_template,
    ensure_default_recipe_templates,
    get_training_template,
    list_training_templates,
    promote_template,
    update_template_promotion_state,
    validate_run_contract,
)

router = APIRouter(prefix="/templates", tags=["templates"], dependencies=[Depends(require_api_key)])


@router.post("", response_model=TrainingTemplateResponse)
def create_training_template_endpoint(
    payload: TrainingTemplateCreateRequest,
    session: Session = Depends(get_session),
) -> TrainingTemplateResponse:
    return create_training_template(session, payload)


@router.get("", response_model=list[TrainingTemplateResponse])
def list_training_templates_endpoint(session: Session = Depends(get_session)) -> list[TrainingTemplateResponse]:
    return list_training_templates(session)


@router.post("/bootstrap-default-recipes", response_model=list[TrainingTemplateResponse])
def bootstrap_default_recipes_endpoint(
    session: Session = Depends(get_session),
) -> list[TrainingTemplateResponse]:
    return ensure_default_recipe_templates(session)


@router.get("/{template_id}", response_model=TrainingTemplateResponse)
def get_training_template_endpoint(
    template_id: str,
    session: Session = Depends(get_session),
) -> TrainingTemplateResponse:
    template = get_training_template(session, template_id)
    if not template:
        raise HTTPException(status_code=404, detail="Training template not found")
    return template


@router.post("/{template_id}/validate-run-contract", response_model=RunContractValidationResponse)
def validate_run_contract_endpoint(
    template_id: str,
    payload: RunContractValidationRequest,
    session: Session = Depends(get_session),
) -> RunContractValidationResponse:
    result = validate_run_contract(session, template_id, payload)
    if not result:
        raise HTTPException(status_code=404, detail="Training template not found")
    return result


@router.post("/{template_id}/promotion-state", response_model=TrainingTemplateResponse)
def update_template_promotion_state_endpoint(
    template_id: str,
    payload: TemplatePromotionUpdateRequest,
    session: Session = Depends(get_session),
) -> TrainingTemplateResponse:
    template = update_template_promotion_state(
        session,
        template_id,
        payload.state,
        payload.actor_role,
        payload.notes,
    )
    if not template:
        raise HTTPException(status_code=404, detail="Training template not found")
    return template


@router.post("/{template_id}/promote", response_model=TrainingTemplateResponse)
def promote_template_endpoint(
    template_id: str,
    payload: TemplatePromotionActionRequest,
    session: Session = Depends(get_session),
) -> TrainingTemplateResponse:
    try:
        template = promote_template(session, template_id, payload.actor_role, payload.notes)
    except ValueError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if not template:
        raise HTTPException(status_code=404, detail="Training template not found")
    return template


@router.post("/{template_id}/deprecate", response_model=TrainingTemplateResponse)
def deprecate_template_endpoint(
    template_id: str,
    payload: TemplatePromotionActionRequest,
    session: Session = Depends(get_session),
) -> TrainingTemplateResponse:
    try:
        template = deprecate_template(session, template_id, payload.actor_role, payload.notes)
    except ValueError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if not template:
        raise HTTPException(status_code=404, detail="Training template not found")
    return template
