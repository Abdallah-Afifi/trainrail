import json

from sqlmodel import Session, select

from trainrail_api.models.training_template import TrainingTemplate
from trainrail_api.schemas.templates import (
    RunContractValidationRequest,
    RunContractValidationResponse,
    TrainingTemplateCreateRequest,
    TrainingTemplateResponse,
)

_DEFAULT_CONTRACTS: dict[str, dict] = {
    "sft": {
        "required_config_keys": ["epochs"],
        "allowed_trainers": ["qlora-sft", "sft"],
    },
    "dpo": {
        "required_config_keys": ["epochs", "beta"],
        "allowed_trainers": ["dpo"],
    },
    "preference_optimization": {
        "required_config_keys": ["epochs", "preference_weight"],
        "allowed_trainers": ["preference-optimization", "orpo"],
    },
}


def create_training_template(
    session: Session,
    payload: TrainingTemplateCreateRequest,
) -> TrainingTemplateResponse:
    default_contract = _DEFAULT_CONTRACTS[payload.template_type]
    required_config_keys = payload.required_config_keys or default_contract["required_config_keys"]
    allowed_trainers = payload.allowed_trainers or default_contract["allowed_trainers"]

    template = TrainingTemplate(
        name=payload.name,
        template_type=payload.template_type,
        spec_json=json.dumps(
            {
                "required_config_keys": required_config_keys,
                "allowed_trainers": allowed_trainers,
                "description": payload.description,
            },
            sort_keys=True,
        ),
    )
    session.add(template)
    session.commit()
    session.refresh(template)
    return _to_template_response(template)


def list_training_templates(session: Session) -> list[TrainingTemplateResponse]:
    templates = list(session.exec(select(TrainingTemplate).order_by(TrainingTemplate.created_at.desc())))
    return [_to_template_response(item) for item in templates]


def get_training_template(session: Session, template_id: str) -> TrainingTemplateResponse | None:
    template = session.exec(select(TrainingTemplate).where(TrainingTemplate.id == template_id)).first()
    if not template:
        return None
    return _to_template_response(template)


def validate_run_contract(
    session: Session,
    template_id: str,
    payload: RunContractValidationRequest,
) -> RunContractValidationResponse | None:
    template = session.exec(select(TrainingTemplate).where(TrainingTemplate.id == template_id)).first()
    if not template:
        return None

    spec = json.loads(template.spec_json)
    required_config_keys = spec.get("required_config_keys", [])
    allowed_trainers = spec.get("allowed_trainers", [])

    missing_config_keys = [key for key in required_config_keys if key not in payload.config]
    trainer_allowed = payload.trainer in allowed_trainers

    remediation: list[str] = []
    if missing_config_keys:
        remediation.append(
            f"Add required config keys: {', '.join(missing_config_keys)}."
        )
    if not trainer_allowed:
        remediation.append(
            f"Use one of allowed trainers: {', '.join(allowed_trainers)}."
        )

    result = "pass" if not missing_config_keys and trainer_allowed else "fail"

    return RunContractValidationResponse(
        training_template_id=template.id,
        template_type=template.template_type,
        result=result,
        missing_config_keys=missing_config_keys,
        trainer_allowed=trainer_allowed,
        remediation=remediation,
    )


def _to_template_response(template: TrainingTemplate) -> TrainingTemplateResponse:
    spec = json.loads(template.spec_json)
    return TrainingTemplateResponse(
        training_template_id=template.id,
        name=template.name,
        template_type=template.template_type,
        required_config_keys=spec.get("required_config_keys", []),
        allowed_trainers=spec.get("allowed_trainers", []),
        description=spec.get("description"),
        created_at=template.created_at,
    )
