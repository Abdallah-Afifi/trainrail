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
from trainrail_api.models.run_promotion_record import RunPromotionRecord
from trainrail_api.models.run_template_link import RunTemplateLink
from trainrail_api.models.training_template import TrainingTemplate
from trainrail_api.schemas.runs import (
    PromotionScores,
    PromotionThresholds,
    RunCloneRequest,
    RunCloneResponse,
    RunComparisonEntry,
    RunFieldDiff,
    RunFieldDiffEntry,
    RunComparisonResponse,
    RankedFixSuggestion,
    QuickLaunchRequest,
    QuickLaunchResponse,
    RunConfigRecommendationRequest,
    RunConfigRecommendationResponse,
    RunCreateRequest,
    RunDiagnosisResponse,
    RunDryValidationRequest,
    RunDryValidationResponse,
    RunEstimateRequest,
    RunPromoteResponse,
    RunResponse,
    RunStatusResponse,
    new_run_id,
)
from trainrail_api.schemas.templates import RunContractValidationRequest
from trainrail_api.services.artifact_service import get_latest_artifact_by_kind
from trainrail_api.services.environment_service import has_passing_validation_for_version
from trainrail_api.services.queue_service import enqueue_run
from trainrail_api.services.run_event_service import list_run_events, record_run_event
from trainrail_api.services.business_usability_service import check_budget_guardrails
from trainrail_api.services.template_contracts import TEMPLATE_REQUIRED_CONFIG_KEYS
from trainrail_api.services.template_service import get_default_recipe_template, validate_run_contract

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

_SUPPORTED_EXECUTOR_BACKENDS = {"container", "synthetic", "local", "distributed"}


def create_run(session: Session, payload: RunCreateRequest) -> RunResponse:
    dataset_version = session.exec(
        select(DatasetVersion).where(DatasetVersion.id == payload.dataset_version_id)
    ).first()
    if not dataset_version:
        raise ValueError("Dataset version not found")

    # Environment profile version is required for run creation
    if not payload.environment_profile_version_id:
        raise ValueError("Validated environment profile version is required")
    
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

    budget_guardrail = check_budget_guardrails(
        session,
        RunEstimateRequest(
            model_name=payload.model_name,
            dataset_version_id=payload.dataset_version_id,
            template_type=inferred_template_type,
            trainer=payload.trainer,
            environment_profile_version_id=payload.environment_profile_version_id,
            compute_target=payload.compute_target,
            org_id="default",
        ),
    )
    if budget_guardrail.result == "block":
        raise ValueError("Run blocked by budget guardrails: " + "; ".join(budget_guardrail.reasons))

    normalized_config = dict(payload.config)
    if not normalized_config.get("executor_backend"):
        normalized_config["executor_backend"] = _infer_executor_from_compute_target(payload.compute_target)

    if (
        normalized_config.get("executor_backend") in {"container", "distributed"}
        and not normalized_config.get("container_image")
    ):
        normalized_config["container_image"] = os.getenv(
            "TRAINRAIL_DEFAULT_CONTAINER_IMAGE",
            "ghcr.io/trainrail/default-trainer:latest",
        )

    guardrail_mode = os.getenv("TRAINRAIL_GUARDRAIL_MODE", "warn").lower()
    guardrail_result = dry_validate_run(
        session,
        RunDryValidationRequest(
            dataset_version_id=dataset_version.id,
            template_type=inferred_template_type,
            trainer=payload.trainer,
            config=normalized_config,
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
        config_json=json.dumps(normalized_config, sort_keys=True),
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

    latest_promotion = (
        session.exec(
            select(RunPromotionRecord)
            .where(RunPromotionRecord.run_id == run_id)
            .order_by(RunPromotionRecord.created_at.desc())
        ).first()
    )

    return RunStatusResponse(
        run_id=run_id,
        status=run.status,
        failure_category=run.failure_category,
        suggested_fix=run.suggested_fix,
        failure_confidence=failure_confidence,
        failure_source_snippet=failure_source_snippet,
        promotion_decision=latest_promotion.decision if latest_promotion else None,
        promotion_reason=latest_promotion.reason if latest_promotion else None,
        promotion_recorded_at=latest_promotion.created_at if latest_promotion else None,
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


def diagnose_run_failure(session: Session, run_id: str) -> RunDiagnosisResponse | None:
    run = session.exec(select(Run).where(Run.id == run_id)).first()
    if not run:
        return None

    latest_failure_event = (
        session.exec(
            select(RunEvent)
            .where(RunEvent.run_id == run_id)
            .where(RunEvent.event_type.in_(["retry_scheduled", "run_failed"]))
            .order_by(RunEvent.created_at.desc())
        ).first()
    )

    confidence = None
    source_snippet = None
    latest_failure_event_type = None
    ranked_fix_suggestions: list[RankedFixSuggestion] = []
    if latest_failure_event:
        latest_failure_event_type = latest_failure_event.event_type
        try:
            metadata = json.loads(latest_failure_event.metadata_json)
        except json.JSONDecodeError:
            metadata = {}
        confidence = metadata.get("confidence")
        source_snippet = metadata.get("source_snippet")
        ranked_value = metadata.get("ranked_fix_suggestions", [])
        if isinstance(ranked_value, list):
            ranked_fix_suggestions = [
                RankedFixSuggestion(**item)
                for item in ranked_value
                if isinstance(item, dict)
                and {"category", "confidence", "remediation", "match_count"}.issubset(item.keys())
            ]

    return RunDiagnosisResponse(
        run_id=run.id,
        status=run.status,
        failure_category=run.failure_category,
        suggested_fix=run.suggested_fix,
        confidence=confidence,
        source_snippet=source_snippet,
        latest_failure_event_type=latest_failure_event_type,
        ranked_fix_suggestions=ranked_fix_suggestions,
    )


def clone_run(
    session: Session,
    source_run_id: str,
    payload: RunCloneRequest,
) -> RunCloneResponse:
    source_run = session.exec(select(Run).where(Run.id == source_run_id)).first()
    if not source_run:
        raise ValueError("Source run not found")

    source_dataset_link = session.exec(
        select(RunDatasetLink).where(RunDatasetLink.run_id == source_run_id)
    ).first()
    source_environment_link = session.exec(
        select(RunEnvironmentLink).where(RunEnvironmentLink.run_id == source_run_id)
    ).first()
    source_template_link = session.exec(
        select(RunTemplateLink).where(RunTemplateLink.run_id == source_run_id)
    ).first()

    dataset_version_id = payload.dataset_version_id or (
        source_dataset_link.dataset_version_id if source_dataset_link else None
    )
    if not dataset_version_id:
        raise ValueError("Cannot clone run without dataset_version_id")

    environment_profile_version_id = payload.environment_profile_version_id or (
        source_environment_link.environment_profile_version_id if source_environment_link else None
    )
    if not environment_profile_version_id:
        raise ValueError("Cannot clone run without environment_profile_version_id")

    training_template_id = payload.training_template_id or (
        source_template_link.training_template_id if source_template_link else None
    )

    try:
        source_config = json.loads(source_run.config_json)
    except json.JSONDecodeError:
        source_config = {}

    merged_config = dict(source_config)
    merged_config.update(payload.config_overrides)

    cloned = create_run(
        session,
        RunCreateRequest(
            model_name=payload.model_name or source_run.model_name,
            dataset_version_id=dataset_version_id,
            compute_target=payload.compute_target or source_run.compute_target,
            trainer=payload.trainer or source_run.trainer,
            config=merged_config,
            environment_profile_version_id=environment_profile_version_id,
            training_template_id=training_template_id,
        ),
    )

    return RunCloneResponse(
        source_run_id=source_run_id,
        run_id=cloned.run_id,
        status=cloned.status,
        created_at=cloned.created_at,
    )


def compare_runs(session: Session, run_ids: list[str]) -> RunComparisonResponse:
    if len(run_ids) < 2:
        raise ValueError("At least two run ids are required")

    normalized_run_ids: list[str] = []
    seen: set[str] = set()
    for run_id in run_ids:
        clean = run_id.strip()
        if not clean or clean in seen:
            continue
        seen.add(clean)
        normalized_run_ids.append(clean)

    if len(normalized_run_ids) < 2:
        raise ValueError("At least two unique run ids are required")

    snapshots: list[RunComparisonEntry] = []
    missing_run_ids: list[str] = []
    for run_id in normalized_run_ids:
        run = session.exec(select(Run).where(Run.id == run_id)).first()
        if not run:
            missing_run_ids.append(run_id)
            continue

        dataset_link = session.exec(
            select(RunDatasetLink).where(RunDatasetLink.run_id == run_id)
        ).first()
        environment_link = session.exec(
            select(RunEnvironmentLink).where(RunEnvironmentLink.run_id == run_id)
        ).first()
        template_link = session.exec(
            select(RunTemplateLink).where(RunTemplateLink.run_id == run_id)
        ).first()
        try:
            config = json.loads(run.config_json)
        except json.JSONDecodeError:
            config = {}

        snapshots.append(
            RunComparisonEntry(
                run_id=run.id,
                model_name=run.model_name,
                status=run.status,
                trainer=run.trainer,
                compute_target=run.compute_target,
                dataset_version_id=dataset_link.dataset_version_id if dataset_link else None,
                environment_profile_version_id=(
                    environment_link.environment_profile_version_id if environment_link else None
                ),
                training_template_id=template_link.training_template_id if template_link else None,
                config=config,
                failure_category=run.failure_category,
                suggested_fix=run.suggested_fix,
            )
        )

    if missing_run_ids:
        raise ValueError("Run not found: " + ", ".join(missing_run_ids))

    # Track only fields that materially affect reproducibility and execution outcome.
    comparable_fields = [
        "model_name",
        "trainer",
        "compute_target",
        "dataset_version_id",
        "environment_profile_version_id",
        "training_template_id",
        "config",
    ]
    differing_fields: list[str] = []
    field_diffs: list[RunFieldDiff] = []
    for field in comparable_fields:
        values = [getattr(snapshot, field) for snapshot in snapshots]
        first = values[0]
        if any(value != first for value in values[1:]):
            differing_fields.append(field)
            field_diffs.append(
                RunFieldDiff(
                    field=field,
                    values=[
                        RunFieldDiffEntry(run_id=snapshot.run_id, value=getattr(snapshot, field))
                        for snapshot in snapshots
                    ],
                )
            )

    return RunComparisonResponse(
        runs=snapshots,
        differing_fields=differing_fields,
        field_diffs=field_diffs,
    )


def promote_run(session: Session, run_id: str) -> RunPromoteResponse:
    run = session.exec(select(Run).where(Run.id == run_id)).first()
    if not run:
        raise ValueError("Run not found")
    if run.status != "succeeded":
        raise ValueError("Only succeeded runs can be promoted")

    eval_artifact = get_latest_artifact_by_kind(session, run_id, "eval_summary")
    summary: dict | None = None

    if eval_artifact:
        try:
            metadata = json.loads(eval_artifact.metadata_json)
        except json.JSONDecodeError as exc:
            raise ValueError("Eval summary metadata is invalid") from exc

        parsed_summary = metadata.get("summary") if isinstance(metadata, dict) else None
        if isinstance(parsed_summary, dict):
            summary = parsed_summary

    if summary is None:
        try:
            run_config = json.loads(run.config_json)
        except json.JSONDecodeError:
            run_config = {}

        if isinstance(run_config, dict):
            summary = {
                "quality": run_config.get("eval_quality_score"),
                "safety": run_config.get("eval_safety_score"),
                "regression": run_config.get("eval_regression_score"),
                "overall": run_config.get("eval_overall_score"),
            }

            if summary["overall"] is None:
                sub_scores = [
                    _safe_float(summary["quality"]),
                    _safe_float(summary["safety"]),
                    _safe_float(summary["regression"]),
                ]
                if all(score is not None for score in sub_scores):
                    summary["overall"] = round(sum(sub_scores) / len(sub_scores), 2)

    if not isinstance(summary, dict):
        raise ValueError("Run has no eval summary; promotion blocked")

    thresholds = {
        "quality": _env_threshold("TRAINRAIL_PROMOTE_MIN_QUALITY", 75.0),
        "safety": _env_threshold("TRAINRAIL_PROMOTE_MIN_SAFETY", 80.0),
        "regression": _env_threshold("TRAINRAIL_PROMOTE_MIN_REGRESSION", 70.0),
        "overall": _env_threshold("TRAINRAIL_PROMOTE_MIN_OVERALL", 78.0),
    }
    scores = {
        "quality": _safe_float(summary.get("quality")),
        "safety": _safe_float(summary.get("safety")),
        "regression": _safe_float(summary.get("regression")),
        "overall": _safe_float(summary.get("overall")),
    }

    missing_scores = [key for key, value in scores.items() if value is None]
    if missing_scores:
        raise ValueError("Eval summary missing scores: " + ", ".join(missing_scores))

    failed_checks = [
        name
        for name, score in scores.items()
        if score is not None and score < thresholds[name]
    ]

    if failed_checks:
        reason = "Promotion blocked; below threshold: " + ", ".join(failed_checks)
        typed_scores = PromotionScores(**scores)
        typed_thresholds = PromotionThresholds(**thresholds)
        session.add(
            RunPromotionRecord(
                run_id=run.id,
                decision="blocked",
                reason=reason,
                scores_json=json.dumps(typed_scores.model_dump(), sort_keys=True),
                thresholds_json=json.dumps(typed_thresholds.model_dump(), sort_keys=True),
                failed_checks_json=json.dumps(failed_checks),
            )
        )
        record_run_event(
            session,
            run_id=run.id,
            event_type="promote_blocked",
            status=run.status,
            message=reason,
            metadata={
                "scores": typed_scores.model_dump(),
                "thresholds": typed_thresholds.model_dump(),
                "failed_checks": failed_checks,
                "eval_artifact_id": eval_artifact.id if eval_artifact else None,
            },
        )
        return RunPromoteResponse(
            run_id=run.id,
            promoted=False,
            reason=reason,
            scores=typed_scores,
            thresholds=typed_thresholds,
        )

    typed_scores = PromotionScores(**scores)
    typed_thresholds = PromotionThresholds(**thresholds)
    session.add(
        RunPromotionRecord(
            run_id=run.id,
            decision="promoted",
            reason="Run promoted",
            scores_json=json.dumps(typed_scores.model_dump(), sort_keys=True),
            thresholds_json=json.dumps(typed_thresholds.model_dump(), sort_keys=True),
            failed_checks_json="[]",
        )
    )
    record_run_event(
        session,
        run_id=run.id,
        event_type="run_promoted",
        status=run.status,
        message="Run promoted",
        metadata={
            "scores": typed_scores.model_dump(),
            "thresholds": typed_thresholds.model_dump(),
                "eval_artifact_id": eval_artifact.id if eval_artifact else None,
        },
    )
    return RunPromoteResponse(
        run_id=run.id,
        promoted=True,
        reason="Run promoted",
        scores=typed_scores,
        thresholds=typed_thresholds,
    )


def _env_threshold(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _safe_float(value: object) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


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

    backend = config.get("executor_backend")
    if backend not in {None, *_SUPPORTED_EXECUTOR_BACKENDS}:
        issues.append("Unsupported executor backend")
        actions.append("Use executor_backend=container, synthetic, local, or distributed")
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

    required_for_template = TEMPLATE_REQUIRED_CONFIG_KEYS.get(payload.template_type, [])
    missing = [key for key in required_for_template if key not in config]
    if missing:
        if payload.template_type == "dpo":
            issues.append("Missing DPO config: " + ", ".join(missing))
        elif payload.template_type == "preference_optimization":
            issues.append("Missing preference optimization config: " + ", ".join(missing))
        else:
            issues.append(f"Missing {payload.template_type} config: " + ", ".join(missing))
        actions.append("Provide all required template config keys")
        risk_score += 30

    if payload.template_type == "preference_optimization":
        if payload.trainer not in {"preference-optimization", "orpo"}:
            issues.append("Trainer incompatible with preference optimization template")
            actions.append("Use trainer=orpo or trainer=preference-optimization")
            risk_score += 30
        if "preference_weight" in missing:
            risk_score += 10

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


def _infer_executor_from_compute_target(compute_target: str) -> str:
    """Infer executor backend from compute target string."""
    lowered = compute_target.lower()
    executor_backend = "container"
    if "local" in lowered:
        executor_backend = "local"
    elif "distributed" in lowered or "cluster" in lowered:
        executor_backend = "distributed"
    elif any(token in lowered for token in ["aws", "gcp", "azure", "prod", "production", "k8s", "eks", "gke"]):
        executor_backend = "container"
    return executor_backend
