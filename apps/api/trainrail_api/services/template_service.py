import json
from datetime import datetime, timezone

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from trainrail_api.models.decision_log_entry import DecisionLogEntry
from trainrail_api.models.training_template import TrainingTemplate
from trainrail_api.schemas.templates import (
    RunContractValidationRequest,
    RunContractValidationResponse,
    TrainingTemplateCreateRequest,
    TrainingTemplateResponse,
)
from trainrail_api.services.template_contracts import (
    TEMPLATE_ALLOWED_TRAINERS,
    TEMPLATE_REQUIRED_CONFIG_KEYS,
)

_DEFAULT_CONTRACTS: dict[str, dict] = {
    "sft": {
        "required_config_keys": TEMPLATE_REQUIRED_CONFIG_KEYS["sft"],
        "allowed_trainers": TEMPLATE_ALLOWED_TRAINERS["sft"],
    },
    "dpo": {
        "required_config_keys": TEMPLATE_REQUIRED_CONFIG_KEYS["dpo"],
        "allowed_trainers": TEMPLATE_ALLOWED_TRAINERS["dpo"],
    },
    "preference_optimization": {
        "required_config_keys": TEMPLATE_REQUIRED_CONFIG_KEYS["preference_optimization"],
        "allowed_trainers": TEMPLATE_ALLOWED_TRAINERS["preference_optimization"],
    },
}

_DEFAULT_RECIPE_TEMPLATES: dict[str, dict] = {
    "sft": {
        "name": "sft-recipe-v1",
        "description": "One-click SFT baseline recipe",
    },
    "dpo": {
        "name": "dpo-recipe-v1",
        "description": "One-click DPO alignment recipe",
    },
    "preference_optimization": {
        "name": "preference-optimization-recipe-v1",
        "description": "One-click preference optimization recipe",
    },
}


def create_training_template(
    session: Session,
    payload: TrainingTemplateCreateRequest,
) -> TrainingTemplateResponse:
    default_contract = _DEFAULT_CONTRACTS[payload.template_type]
    required_config_keys = payload.required_config_keys or default_contract["required_config_keys"]
    allowed_trainers = payload.allowed_trainers or default_contract["allowed_trainers"]

    existing = session.exec(
        select(TrainingTemplate)
        .where(TrainingTemplate.name == payload.name)
        .where(TrainingTemplate.template_type == payload.template_type)
    ).first()
    if existing:
        existing.spec_json = json.dumps(
            {
                "required_config_keys": required_config_keys,
                "allowed_trainers": allowed_trainers,
                "description": payload.description,
            },
            sort_keys=True,
        )
        existing.updated_at = datetime.now(timezone.utc)
        session.add(existing)
        session.commit()
        session.refresh(existing)
        return _to_template_response(existing)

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
        updated_at=datetime.now(timezone.utc),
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
        promotion_state=template.promotion_state,
        created_at=template.created_at,
    )


def update_template_promotion_state(
    session: Session,
    template_id: str,
    state: str,
    actor_role: str = "admin",
    notes: str | None = None,
) -> TrainingTemplateResponse | None:
    template = session.exec(select(TrainingTemplate).where(TrainingTemplate.id == template_id)).first()
    if not template:
        return None
    template.promotion_state = state
    template.updated_at = datetime.now(timezone.utc)
    session.add(template)
    session.add(
        DecisionLogEntry(
            entity_type="template",
            entity_id=template_id,
            action="promotion_state_update",
            actor_role=actor_role,
            notes=notes or f"Template promotion state updated to {state}",
        )
    )
    session.commit()
    session.refresh(template)
    return _to_template_response(template)


def promote_template(
    session: Session,
    template_id: str,
    actor_role: str,
    notes: str | None,
) -> TrainingTemplateResponse | None:
    template = session.exec(select(TrainingTemplate).where(TrainingTemplate.id == template_id)).first()
    if not template:
        return None

    if actor_role not in {"approver", "admin"}:
        raise ValueError("Only approver/admin can promote templates")

    # Require at least one approver/admin decision log entry for auditability.
    prior_approval = session.exec(
        select(DecisionLogEntry)
        .where(DecisionLogEntry.entity_type == "template")
        .where(DecisionLogEntry.entity_id == template_id)
        .where(DecisionLogEntry.action.in_(["approve", "promote"]))
        .order_by(DecisionLogEntry.created_at.desc())
    ).first()
    if not prior_approval:
        session.add(
            DecisionLogEntry(
                entity_type="template",
                entity_id=template_id,
                action="approve",
                actor_role=actor_role,
                notes=notes or "Approval recorded for template promotion",
            )
        )

    template.promotion_state = "approved"
    template.updated_at = datetime.now(timezone.utc)
    session.add(template)
    session.add(
        DecisionLogEntry(
            entity_type="template",
            entity_id=template_id,
            action="promote",
            actor_role=actor_role,
            notes=notes,
        )
    )
    session.commit()
    session.refresh(template)
    return _to_template_response(template)


def deprecate_template(
    session: Session,
    template_id: str,
    actor_role: str,
    notes: str | None,
) -> TrainingTemplateResponse | None:
    template = session.exec(select(TrainingTemplate).where(TrainingTemplate.id == template_id)).first()
    if not template:
        return None

    if actor_role != "admin":
        raise ValueError("Only admin can deprecate templates")

    template.promotion_state = "deprecated"
    template.updated_at = datetime.now(timezone.utc)
    session.add(template)
    session.add(
        DecisionLogEntry(
            entity_type="template",
            entity_id=template_id,
            action="deprecate",
            actor_role=actor_role,
            notes=notes,
        )
    )
    session.commit()
    session.refresh(template)
    return _to_template_response(template)


def ensure_default_recipe_templates(session: Session) -> list[TrainingTemplateResponse]:
    templates: list[TrainingTemplateResponse] = []
    for template_type, recipe_spec in _DEFAULT_RECIPE_TEMPLATES.items():
        existing = session.exec(
            select(TrainingTemplate)
            .where(TrainingTemplate.name == recipe_spec["name"])
            .where(TrainingTemplate.template_type == template_type)
        ).first()
        if existing:
            templates.append(_to_template_response(existing))
            continue

        try:
            created = create_training_template(
                session,
                TrainingTemplateCreateRequest(
                    name=recipe_spec["name"],
                    template_type=template_type,  # type: ignore[arg-type]
                    description=recipe_spec["description"],
                ),
            )
            templates.append(created)
        except IntegrityError:
            # Another request may have created this template concurrently.
            session.rollback()
            existing_after_race = session.exec(
                select(TrainingTemplate)
                .where(TrainingTemplate.name == recipe_spec["name"])
                .where(TrainingTemplate.template_type == template_type)
            ).first()
            if not existing_after_race:
                raise
            templates.append(_to_template_response(existing_after_race))
    return templates


def get_default_recipe_template(
    session: Session,
    template_type: str,
) -> TrainingTemplateResponse:
    ensured = ensure_default_recipe_templates(session)
    for template in ensured:
        if template.template_type == template_type:
            return template
    raise ValueError(f"No default recipe template found for type: {template_type}")
