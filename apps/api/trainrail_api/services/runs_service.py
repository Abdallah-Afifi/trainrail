import json
import os

from sqlmodel import Session, select

from trainrail_api.models.dataset_quality_report import DatasetQualityReport
from trainrail_api.models.dataset_version import DatasetVersion
from trainrail_api.models.environment_profile_version import EnvironmentProfileVersion
from trainrail_api.models.run import Run
from trainrail_api.models.run_dataset_link import RunDatasetLink
from trainrail_api.models.run_environment_link import RunEnvironmentLink
from trainrail_api.models.run_event import RunEvent
from trainrail_api.models.run_template_link import RunTemplateLink
from trainrail_api.models.training_template import TrainingTemplate
from trainrail_api.schemas.runs import (
    QuickLaunchRequest,
    QuickLaunchResponse,
    RunConfigRecommendationRequest,
    RunConfigRecommendationResponse,
    RunCreateRequest,
    RunDryValidationRequest,
    RunDryValidationResponse,
    RunResponse,
    RunStatusResponse,
    new_run_id,
)
from trainrail_api.schemas.templates import RunContractValidationRequest
from trainrail_api.services.environment_service import has_passing_validation_for_version
from trainrail_api.services.environment_recommender import recommend_environment
from trainrail_api.services.queue_service import enqueue_run
from trainrail_api.services.run_event_service import list_run_events, record_run_event
from trainrail_api.services.template_service import get_default_recipe_template, validate_run_contract
from trainrail_api.schemas.environments import EnvironmentRecommendationRequest

_GOAL_TO_TEMPLATE_TYPE = {
    "chat_sft": "sft",
    "alignment_dpo": "dpo",
    "preference_optimization": "preference_optimization",
}

_DEFAULT_TRAINER_BY_TEMPLATE = {
    "sft": "qlora-sft",
    "dpo": "dpo",
    "preference_optimization": "preference-optimization",
}
_TEMPLATE_BY_TRAINER = {
    "qlora-sft": "sft",
    "sft": "sft",
    "dpo": "dpo",
    "preference-optimization": "preference_optimization",
    "orpo": "preference_optimization",
}

_DEFAULT_CONFIGS = {
    "small": {
        "epochs": 1,
        "batch_size": 2,
        "learning_rate": 0.0002,
        "max_seq_len": 1024,
        "precision": "fp16",
        "gradient_checkpointing": True,
        "executor_backend": "container",
    },
    "medium": {
        "epochs": 2,
        "batch_size": 4,
        "learning_rate": 0.0001,
        "max_seq_len": 2048,
        "precision": "bf16",
        "gradient_checkpointing": True,
        "executor_backend": "container",
    },
    "large": {
        "epochs": 3,
        "batch_size": 8,
        "learning_rate": 0.00005,
        "max_seq_len": 4096,
        "precision": "bf16",
        "gradient_checkpointing": False,
        "executor_backend": "container",
    },
}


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

    _enforce_dataset_readiness_policy(session, dataset_version.id)

    training_template = None
    template_contract_result = None
    if payload.training_template_id:
        training_template = session.exec(
            select(TrainingTemplate).where(TrainingTemplate.id == payload.training_template_id)
        ).first()
        if not training_template:
            raise ValueError("Training template not found")

        template_contract_result = validate_run_contract(
            session,
            payload.training_template_id,
            payload=RunContractValidationRequest(trainer=payload.trainer, config=payload.config),
        )
        if not template_contract_result or template_contract_result.result != "pass":
            raise ValueError("Run payload does not satisfy training template contract")

    inferred_template_type = (
        training_template.template_type
        if training_template
        else _TEMPLATE_BY_TRAINER.get(payload.trainer, "sft")
    )

    guardrail_mode = os.getenv("TRAINRAIL_GUARDRAIL_MODE", "warn").lower()
    guardrail_result = dry_validate_run(
        session,
        RunDryValidationRequest(
            dataset_version_id=dataset_version.id,
            template_type=inferred_template_type,
            trainer=payload.trainer,
            config=payload.config,
            environment_profile_version_id=payload.environment_profile_version_id,
            guardrail_mode="block" if guardrail_mode == "block" else "warn",
        ),
    )
    if guardrail_result.result == "block" and guardrail_mode == "block":
        raise ValueError(
            "Run blocked by guardrails: " + "; ".join(guardrail_result.issues)
        )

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


def recommend_run_config(
    session: Session,
    payload: RunConfigRecommendationRequest,
) -> RunConfigRecommendationResponse:
    dataset_version = session.exec(
        select(DatasetVersion).where(DatasetVersion.id == payload.dataset_version_id)
    ).first()
    if not dataset_version:
        raise ValueError("Dataset version not found")

    base = dict(_DEFAULT_CONFIGS[payload.budget_tier])
    rationale = [f"Applied {payload.budget_tier} budget defaults"]
    trainer = payload.trainer or _DEFAULT_TRAINER_BY_TEMPLATE[payload.template_type]

    if payload.template_type == "dpo":
        base["beta"] = 0.1
        base["reference_model"] = payload.model_name
        rationale.append("Added DPO-specific defaults (beta/reference_model)")

    if payload.template_type == "preference_optimization":
        base["preference_weight"] = 0.5
        rationale.append("Added preference optimization weight default")

    if dataset_version.row_count < 5000:
        base["epochs"] = max(1, base["epochs"] + 1)
        rationale.append("Increased epochs for smaller dataset")

    return RunConfigRecommendationResponse(
        template_type=payload.template_type,
        trainer=trainer,
        recommended_config=base,
        rationale=rationale,
    )


def dry_validate_run(
    session: Session,
    payload: RunDryValidationRequest,
) -> RunDryValidationResponse:
    issues: list[str] = []
    actions: list[str] = []
    risk_score = 0
    config = payload.config or {}

    dataset_version = session.exec(
        select(DatasetVersion).where(DatasetVersion.id == payload.dataset_version_id)
    ).first()
    if not dataset_version:
        return RunDryValidationResponse(
            result="block",
            risk_score=100,
            issues=["Dataset version not found"],
            recommended_actions=["Use a valid dataset_version_id"],
        )

    if payload.environment_profile_version_id:
        environment_profile_version = session.exec(
            select(EnvironmentProfileVersion).where(
                EnvironmentProfileVersion.id == payload.environment_profile_version_id
            )
        ).first()
        if not environment_profile_version:
            issues.append("Environment profile version not found")
            actions.append("Use a valid environment_profile_version_id")
            risk_score += 35
        elif not has_passing_validation_for_version(session, environment_profile_version.id):
            issues.append("Environment profile version has no passing validation")
            actions.append("Validate environment profile before launch")
            risk_score += 35
    else:
        issues.append("Environment profile version missing")
        actions.append("Attach validated environment profile version")
        risk_score += 30

    if config.get("executor_backend") not in {None, "container", "synthetic"}:
        issues.append("Unsupported executor backend")
        actions.append("Use executor_backend=container or synthetic")
        risk_score += 45

    batch_size_raw = config.get("batch_size", 0)
    try:
        batch_size = int(batch_size_raw or 0)
        if batch_size > 16:
            issues.append("Batch size too high; OOM risk")
            actions.append("Reduce batch_size or enable gradient checkpointing")
            risk_score += 35
    except (TypeError, ValueError):
        issues.append("Invalid batch_size value; must be an integer")
        actions.append("Set batch_size to a valid integer value (e.g. 1-16)")
        risk_score += 20

    if payload.template_type == "dpo":
        required = ["epochs", "beta", "reference_model"]
        missing = [key for key in required if key not in config]
        if missing:
            issues.append("Missing DPO config: " + ", ".join(missing))
            actions.append("Provide all required DPO config keys")
            risk_score += 30

    if payload.template_type == "preference_optimization":
        if payload.trainer not in {"preference-optimization", "orpo"}:
            issues.append("Trainer incompatible with preference optimization template")
            actions.append("Use trainer=orpo or trainer=preference-optimization")
            risk_score += 30
        if "preference_weight" not in config:
            issues.append("Missing preference optimization config: preference_weight")
            actions.append("Provide preference_weight in config")
            risk_score += 40

    readiness = _latest_readiness_score(session, payload.dataset_version_id)
    if readiness is not None and readiness < 60:
        issues.append(f"Dataset readiness score low ({readiness})")
        actions.append("Fix dataset readiness issues before launch")
        risk_score += 35
    elif readiness is not None and readiness < 85:
        issues.append(f"Dataset readiness score moderate ({readiness})")
        actions.append("Review dataset readiness warnings")
        risk_score += 15

    risk_score = min(100, risk_score)
    if risk_score >= 70 and payload.guardrail_mode == "block":
        result = "block"
    elif risk_score >= 40:
        result = "warn"
    else:
        result = "pass"

    return RunDryValidationResponse(
        result=result,
        risk_score=risk_score,
        issues=issues,
        recommended_actions=actions,
    )


def quick_launch_run(session: Session, payload: QuickLaunchRequest) -> QuickLaunchResponse:
    template_type = _GOAL_TO_TEMPLATE_TYPE[payload.goal]
    recipe_template = get_default_recipe_template(session, template_type)

    recommendation = recommend_run_config(
        session,
        RunConfigRecommendationRequest(
            model_name=payload.model_name,
            dataset_version_id=payload.dataset_version_id,
            template_type=template_type,
            budget_tier=payload.budget_tier,
        ),
    )
    merged_config = dict(recommendation.recommended_config)
    merged_config.update(payload.config_overrides)

    dry_result = dry_validate_run(
        session,
        RunDryValidationRequest(
            dataset_version_id=payload.dataset_version_id,
            template_type=template_type,
            trainer=recommendation.trainer,
            config=merged_config,
            environment_profile_version_id=payload.environment_profile_version_id,
            guardrail_mode=payload.guardrail_mode,
        ),
    )
    if dry_result.result == "block":
        raise ValueError("Quick launch blocked by guardrails: " + "; ".join(dry_result.issues))

    created = create_run(
        session,
        RunCreateRequest(
            model_name=payload.model_name,
            dataset_version_id=payload.dataset_version_id,
            compute_target=payload.compute_target or "aws-us-east-1",
            trainer=recommendation.trainer,
            config=merged_config,
            environment_profile_version_id=payload.environment_profile_version_id,
            training_template_id=recipe_template.training_template_id,
        ),
    )

    return QuickLaunchResponse(
        run_id=created.run_id,
        status=created.status,
        created_at=created.created_at,
        training_template_id=recipe_template.training_template_id,
        template_type=template_type,
        trainer=recommendation.trainer,
        recommended_config=merged_config,
        guardrail_result=dry_result.result,
        risk_score=dry_result.risk_score,
        issues=dry_result.issues,
    )


def _latest_readiness_score(session: Session, dataset_version_id: str) -> int | None:
    report = (
        session.exec(
            select(DatasetQualityReport)
            .where(DatasetQualityReport.dataset_version_id == dataset_version_id)
            .order_by(DatasetQualityReport.created_at.desc())
        ).first()
    )
    if not report:
        return None
    try:
        summary = json.loads(report.summary_json)
    except json.JSONDecodeError:
        return report.quality_score

    readiness_raw = summary.get("readiness_score", report.quality_score) if isinstance(summary, dict) else report.quality_score
    try:
        return int(readiness_raw) if readiness_raw is not None else report.quality_score
    except (TypeError, ValueError):
        return report.quality_score


def _enforce_dataset_readiness_policy(session: Session, dataset_version_id: str) -> None:
    enforce = os.getenv("TRAINRAIL_ENFORCE_DATASET_READINESS", "0") == "1"
    if not enforce:
        return

    minimum_score_raw = os.getenv("TRAINRAIL_MIN_DATASET_READINESS_SCORE", "70")
    try:
        minimum_score = int(minimum_score_raw)
    except ValueError:
        minimum_score = 70

    readiness = _latest_readiness_score(session, dataset_version_id)
    if readiness is None:
        raise ValueError("Dataset readiness report missing")
    if readiness < minimum_score:
        raise ValueError(
            f"Dataset readiness score {readiness} is below required minimum {minimum_score}"
        )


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
    from trainrail_api.services.precheck_service import PrecheckService
    
    # Infer executor backend from compute_target
    # container is default, can be overridden based on compute_target patterns
    executor_backend = _infer_executor_from_compute_target(compute_target)
    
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
