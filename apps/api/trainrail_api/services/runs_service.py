import json

from sqlmodel import Session, select

from trainrail_api.models.dataset_version import DatasetVersion
from trainrail_api.models.environment_profile_version import EnvironmentProfileVersion
from trainrail_api.models.run import Run
from trainrail_api.models.run_dataset_link import RunDatasetLink
from trainrail_api.models.run_environment_link import RunEnvironmentLink
from trainrail_api.models.run_event import RunEvent
from trainrail_api.models.run_template_link import RunTemplateLink
from trainrail_api.models.training_template import TrainingTemplate
from trainrail_api.schemas.runs import RunCreateRequest, RunResponse, RunStatusResponse, new_run_id
from trainrail_api.schemas.templates import RunContractValidationRequest
from trainrail_api.services.environment_service import has_passing_validation_for_version
from trainrail_api.services.environment_recommender import recommend_environment
from trainrail_api.services.precheck_service import PrecheckService
from trainrail_api.services.queue_service import enqueue_run
from trainrail_api.services.run_event_service import list_run_events, record_run_event
from trainrail_api.services.template_service import validate_run_contract
from trainrail_api.schemas.environments import EnvironmentRecommendationRequest


def create_run(session: Session, payload: RunCreateRequest) -> RunResponse:
    dataset_version = session.exec(
        select(DatasetVersion).where(DatasetVersion.id == payload.dataset_version_id)
    ).first()
    if not dataset_version:
        raise ValueError("Dataset version not found")

    # If no environment specified, try to recommend one
    environment_profile_version = None
    if not payload.environment_profile_version_id:
        # Try to recommend an environment based on model and recipe
        try:
            # Extract model family from model name
            model_name = payload.model_name
            if "/" in model_name:
                model_family = model_name.split("/")[1]
            else:
                model_family = model_name
            
            # Infer recipe type from trainer
            recipe_type = "sft"  # default
            if "dpo" in payload.trainer.lower():
                recipe_type = "dpo"
            elif "preference" in payload.trainer.lower():
                recipe_type = "preference_optimization"
            
            # Request recommendation
            recommendation_request = EnvironmentRecommendationRequest(
                model_family=model_family,
                recipe_type=recipe_type,
                dataset_size=dataset_version.row_count or 1000,  # Default to 1000 if not specified
                training_strategy=payload.trainer,
                preferred_executor=_infer_executor_from_compute_target(payload.compute_target),
            )
            
            recommendation = recommend_environment(session, recommendation_request)
            if recommendation and recommendation.recommended_profiles:
                # Use the top recommended preset
                top_preset = recommendation.recommended_profiles[0]
                # Try to find or create environment profile version from recommendation
                # For now, we don't auto-create, so we fall back to requiring explicit specification
                environment_profile_version = None
        except Exception:
            # Recommendation failed, will require explicit specification
            environment_profile_version = None
        
        if not environment_profile_version:
            # No environment recommended or found, require explicit specification
            raise ValueError("Validated environment profile version is required")
    else:
        environment_profile_version = session.exec(
            select(EnvironmentProfileVersion).where(
                EnvironmentProfileVersion.id == payload.environment_profile_version_id
            )
        ).first()
        if not environment_profile_version:
            raise ValueError("Environment profile version not found")

    if not has_passing_validation_for_version(session, environment_profile_version.id):
        raise ValueError("Environment profile version must be validated before run creation")

    training_template = None
    template_contract_result = None
    if payload.training_template_id:
        training_template = session.exec(
            select(TrainingTemplate).where(TrainingTemplate.id == payload.training_template_id)
        ).first()
        if not training_template:
            raise ValueError("Training template not found")

        # Precheck run configuration compatibility
        _precheck_run_compatibility(
            training_template_type=training_template.template_type,
            trainer=payload.trainer,
            compute_target=payload.compute_target,
            environment_profile_version=environment_profile_version,
            run_config=payload.config,
        )

        template_contract_result = validate_run_contract(
            session,
            payload.training_template_id,
            payload=RunContractValidationRequest(trainer=payload.trainer, config=payload.config),
        )
        if not template_contract_result or template_contract_result.result != "pass":
            raise ValueError("Run payload does not satisfy training template contract")

    run = Run(
        id=new_run_id(),
        model_name=payload.model_name,
        dataset_uri=dataset_version.source_uri,
        compute_target=payload.compute_target,
        trainer=payload.trainer,
        config_json=json.dumps(payload.config, sort_keys=True),
        status="queued",
    )
    session.add(run)
    session.commit()
    session.refresh(run)

    session.add(RunDatasetLink(run_id=run.id, dataset_version_id=dataset_version.id))
    session.add(
        RunEnvironmentLink(
            run_id=run.id,
            environment_profile_version_id=environment_profile_version.id,
        )
    )
    if training_template:
        session.add(
            RunTemplateLink(run_id=run.id, training_template_id=training_template.id)
        )
    session.commit()

    record_run_event(
        session,
        run_id=run.id,
        event_type="run_created",
        status=run.status,
        message="Run created and queued",
        metadata={
            "trainer": run.trainer,
            "dataset_version_id": dataset_version.id,
            "environment_profile_version_id": environment_profile_version.id,
            "environment_profile_validated": True,
            "training_template_id": training_template.id if training_template else None,
            "training_template_type": training_template.template_type if training_template else None,
        },
    )
    enqueue_run(run.id)
    return RunResponse(run_id=run.id, status=run.status, created_at=run.created_at)


def get_run(session: Session, run_id: str) -> RunStatusResponse | None:
    run = session.exec(select(Run).where(Run.id == run_id)).first()
    if not run:
        return None

    failure_confidence = None
    failure_source_snippet = None
    latest_failure_event = (
        session.exec(
            select(RunEvent)
            .where(RunEvent.run_id == run_id)
            .where(RunEvent.event_type.in_(["retry_scheduled", "run_failed"]))
            .order_by(RunEvent.created_at.desc())
        ).first()
    )
    if latest_failure_event:
        try:
            metadata = json.loads(latest_failure_event.metadata_json)
        except json.JSONDecodeError:
            metadata = {}
        failure_confidence = metadata.get("confidence")
        failure_source_snippet = metadata.get("source_snippet")

    return RunStatusResponse(
        run_id=run_id,
        status=run.status,
        failure_category=run.failure_category,
        suggested_fix=run.suggested_fix,
        failure_confidence=failure_confidence,
        failure_source_snippet=failure_source_snippet,
    )


def get_run_events(session: Session, run_id: str) -> list[dict] | None:
    run = session.exec(select(Run).where(Run.id == run_id)).first()
    if not run:
        return None

    events = list_run_events(session, run_id)
    timeline: list[dict] = []
    for event in events:
        try:
            metadata = json.loads(event.metadata_json)
        except json.JSONDecodeError:
            metadata = {}

        timeline.append(
            {
                "id": event.id,
                "run_id": event.run_id,
                "event_type": event.event_type,
                "status": event.status,
                "message": event.message,
                "metadata_json": event.metadata_json,
                "metadata": metadata,
                "dataset_version_id": metadata.get("dataset_version_id"),
                "environment_profile_version_id": metadata.get("environment_profile_version_id"),
                "training_template_id": metadata.get("training_template_id"),
                "training_template_type": metadata.get("training_template_type"),
                "created_at": event.created_at.isoformat(),
            }
        )
    return timeline


def _precheck_run_compatibility(
    training_template_type: str,
    trainer: str,
    compute_target: str,
    environment_profile_version: EnvironmentProfileVersion,
    run_config: dict,
) -> None:
    """
    Precheck run configuration before creation.
    
    Validates compatibility matrix and config requirements.
    Raises ValueError if incompatibilities are found.
    """
    from trainrail_api.schemas.runs import RunPrecheckRequest
    
    # Infer executor backend from compute_target
    # container is default, can be overridden based on compute_target patterns
    executor_backend = "container"
    if "local" in compute_target.lower():
        executor_backend = "local"
    elif "distributed" in compute_target.lower():
        executor_backend = "distributed"
    
    # Build precheck request
    precheck_request = RunPrecheckRequest(
        template_type=training_template_type,
        trainer=trainer,
        executor_backend=executor_backend,
        environment_profile_id=environment_profile_version.id,
        run_config=run_config,
    )
    
    # Run precheck
    precheck_service = PrecheckService()
    response = precheck_service.precheck(precheck_request)
    
    # Raise error if incompatibilities found
    if not response.is_compatible:
        error_lines = [
            "Run configuration failed compatibility precheck:",
            *response.errors,
        ]
        if response.suggested_fixes:
            error_lines.append("\nSuggested fixes:")
            error_lines.extend(response.suggested_fixes)
        raise ValueError("\n".join(error_lines))


def _infer_executor_from_compute_target(compute_target: str) -> str:
    """Infer executor backend from compute target string."""
    executor_backend = "container"  # default
    if "local" in compute_target.lower():
        executor_backend = "local"
    elif "distributed" in compute_target.lower():
        executor_backend = "distributed"
    return executor_backend
