import json
import time

from sqlmodel import Session, select

from trainrail_api.services.failure_classifier import classify_failure
from trainrail_api.models.run import Run
from trainrail_api.models.run_template_link import RunTemplateLink
from trainrail_api.models.training_template import TrainingTemplate
from trainrail_api.services.artifact_service import get_latest_artifact_by_kind, record_artifact
from trainrail_api.services.queue_service import enqueue_run
from trainrail_api.services.run_event_service import list_run_events
from trainrail_api.services.run_event_service import record_run_event
from trainrail_api.services.business_usability_service import is_run_approved_for_execution
from trainrail_worker.executors.dispatcher import execute_training
from trainrail_worker.state_machine import transition_run


def process_next_queued_run(session: Session) -> bool:
    queued_runs = list(session.exec(select(Run).where(Run.status == "queued").order_by(Run.created_at)))
    run = next((item for item in queued_runs if is_run_approved_for_execution(session, item.id)), None)
    if not run:
        return False
    return _process_run(session, run)


def process_run_by_id(session: Session, run_id: str) -> bool:
    run = session.exec(select(Run).where(Run.id == run_id)).first()
    if not run:
        return False

    if run.status != "queued":
        return False

    if not is_run_approved_for_execution(session, run.id):
        return False

    return _process_run(session, run)


def _process_run(session: Session, run: Run) -> bool:
    started_at = time.perf_counter()

    template_type = _template_type_for_run(session, run.id)
    template_id = _template_id_for_run(session, run.id)
    template_required_keys = _template_required_keys_for_run(session, run.id)

    attempt_number = _next_attempt_number(session, run.id)
    max_attempts = _max_attempts_from_config(run)

    transition_run(run, "provisioning")
    session.add(run)
    session.commit()
    record_run_event(
        session,
        run_id=run.id,
        event_type="status_transition",
        status=run.status,
        message="Run moved to provisioning",
    )

    transition_run(run, "running")
    session.add(run)
    session.commit()
    record_run_event(
        session,
        run_id=run.id,
        event_type="status_transition",
        status=run.status,
        message="Run moved to running",
    )
    record_run_event(
        session,
        run_id=run.id,
        event_type="attempt_started",
        status=run.status,
        message=f"Attempt {attempt_number} started",
        metadata={
            "attempt": attempt_number,
            "max_attempts": max_attempts,
            "training_template_id": template_id,
            "training_template_type": template_type,
        },
    )

    ok, category, fix = execute_training(
        run,
        template_type=template_type,
        required_keys=template_required_keys,
    )
    actual_duration_minutes = _actual_duration_minutes(run, started_at)
    actual_cost = _actual_cost_usd(run, actual_duration_minutes)
    exceeded_reason = _stop_loss_exceeded_reason(run, actual_duration_minutes, actual_cost)
    if exceeded_reason:
        ok = False
        category = "stop_loss"
        fix = exceeded_reason
    if ok:
        transition_run(run, "evaluating")
        session.add(run)
        session.commit()
        record_run_event(
            session,
            run_id=run.id,
            event_type="status_transition",
            status=run.status,
            message="Run moved to evaluating",
        )

        eval_summary = _build_eval_summary(session, run, template_type=template_type)
        record_artifact(
            session,
            run_id=run.id,
            kind="eval_summary",
            uri=f"s3://trainrail-artifacts/{run.id}/eval-summary.json",
            metadata=eval_summary,
        )
        record_run_event(
            session,
            run_id=run.id,
            event_type="run_evaluated",
            status=run.status,
            message="Post-run evaluation completed",
            metadata=eval_summary,
        )

        transition_run(run, "succeeded")
        run.failure_category = None
        run.suggested_fix = None
        record_artifact(
            session,
            run_id=run.id,
            kind="checkpoint",
            uri=f"s3://trainrail-artifacts/{run.id}/checkpoint-last",
            metadata={
                "step": "final",
                "trainer": run.trainer,
                "training_template_type": template_type,
            },
        )
        record_artifact(
            session,
            run_id=run.id,
            kind="model",
            uri=f"s3://trainrail-artifacts/{run.id}/model-final",
            metadata={"format": "safetensors"},
        )
        record_run_event(
            session,
            run_id=run.id,
            event_type="run_completed",
            status=run.status,
            message="Run completed successfully",
            metadata={
                "training_template_id": template_id,
                "training_template_type": template_type,
                "eval_summary_uri": f"s3://trainrail-artifacts/{run.id}/eval-summary.json",
            },
        )
    else:
        classification = classify_failure([str(category), str(fix)])
        run.failure_category = category or classification["category"]
        run.suggested_fix = fix or classification["remediation"]
        record_artifact(
            session,
            run_id=run.id,
            kind="failure_log",
            uri=f"s3://trainrail-artifacts/{run.id}/failure-log.txt",
            metadata={
                "category": run.failure_category,
                "attempt": attempt_number,
                "confidence": classification["confidence"],
                "source_snippet": classification["source_snippet"],
                "training_template_type": template_type,
                "actual_duration_minutes": actual_duration_minutes,
                "actual_cost_usd": actual_cost,
            },
        )

        if attempt_number < max_attempts:
            transition_run(run, "queued")
            session.add(run)
            session.commit()
            record_run_event(
                session,
                run_id=run.id,
                event_type="retry_scheduled",
                status=run.status,
                message=f"Retry scheduled: attempt {attempt_number + 1} of {max_attempts}",
                metadata={
                    "failure_category": run.failure_category,
                    "attempt": attempt_number,
                    "next_attempt": attempt_number + 1,
                    "max_attempts": max_attempts,
                    "confidence": classification["confidence"],
                    "source_snippet": classification["source_snippet"],
                    "actual_duration_minutes": actual_duration_minutes,
                    "actual_cost_usd": actual_cost,
                    "ranked_fix_suggestions": classification.get("ranked_suggestions", []),
                    "training_template_id": template_id,
                    "training_template_type": template_type,
                },
            )
            enqueue_run(run.id)
            return True

        transition_run(run, "failed")
        record_run_event(
            session,
            run_id=run.id,
            event_type="run_failed",
            status=run.status,
            message="Run failed during execution",
            metadata={
                "failure_category": run.failure_category,
                "attempt": attempt_number,
                "max_attempts": max_attempts,
                "confidence": classification["confidence"],
                "source_snippet": classification["source_snippet"],
                "actual_duration_minutes": actual_duration_minutes,
                "actual_cost_usd": actual_cost,
                "ranked_fix_suggestions": classification.get("ranked_suggestions", []),
                "training_template_id": template_id,
                "training_template_type": template_type,
            },
        )

    session.add(run)
    session.commit()
    return True


def _max_attempts_from_config(run: Run) -> int:
    try:
        cfg = json.loads(run.config_json)
    except json.JSONDecodeError:
        return 1

    raw_value = cfg.get("max_attempts", 1)
    try:
        parsed = int(raw_value)
    except (TypeError, ValueError):
        return 1

    return max(1, parsed)


def _actual_duration_minutes(run: Run, started_at: float) -> float:
    measured = max(0.0, (time.perf_counter() - started_at) / 60.0)
    try:
        cfg = json.loads(run.config_json)
    except json.JSONDecodeError:
        return round(measured, 4)

    simulated_raw = cfg.get("simulated_runtime_minutes")
    try:
        simulated = float(simulated_raw)
    except (TypeError, ValueError):
        simulated = 0.0
    return round(max(measured, simulated), 4)


def _actual_cost_usd(run: Run, duration_minutes: float) -> float:
    target = run.compute_target.lower()
    if "local" in target or "dev" in target:
        hourly = 0.8
    elif "cluster" in target or "distributed" in target or "prod" in target:
        hourly = 6.5
    else:
        hourly = 2.2
    return round((duration_minutes / 60.0) * hourly, 4)


def _stop_loss_exceeded_reason(run: Run, duration_minutes: float, cost_usd: float) -> str | None:
    try:
        cfg = json.loads(run.config_json)
    except json.JSONDecodeError:
        return None

    duration_limit = cfg.get("max_duration_minutes")
    budget_limit = cfg.get("max_budget_usd")

    try:
        if duration_limit is not None and duration_minutes > float(duration_limit):
            return f"Stop-loss triggered: duration {duration_minutes:.2f}m exceeded max {float(duration_limit):.2f}m"
    except (TypeError, ValueError):
        pass

    try:
        if budget_limit is not None and cost_usd > float(budget_limit):
            return f"Stop-loss triggered: cost ${cost_usd:.2f} exceeded max ${float(budget_limit):.2f}"
    except (TypeError, ValueError):
        pass

    return None


def _next_attempt_number(session: Session, run_id: str) -> int:
    events = list_run_events(session, run_id)
    started_count = sum(1 for event in events if event.event_type == "attempt_started")
    return started_count + 1


def _template_id_for_run(session: Session, run_id: str) -> str | None:
    link = session.exec(select(RunTemplateLink).where(RunTemplateLink.run_id == run_id)).first()
    return link.training_template_id if link else None


def _template_type_for_run(session: Session, run_id: str) -> str | None:
    template_id = _template_id_for_run(session, run_id)
    if not template_id:
        return None
    template = session.exec(select(TrainingTemplate).where(TrainingTemplate.id == template_id)).first()
    return template.template_type if template else None


def _template_required_keys_for_run(session: Session, run_id: str) -> list[str] | None:
    template_id = _template_id_for_run(session, run_id)
    if not template_id:
        return None

    template = session.exec(select(TrainingTemplate).where(TrainingTemplate.id == template_id)).first()
    if not template:
        return None

    try:
        spec = json.loads(template.spec_json or "{}")
    except json.JSONDecodeError:
        return None

    keys = spec.get("required_config_keys") if isinstance(spec, dict) else None
    if not isinstance(keys, list):
        return None

    return [str(key) for key in keys]


def _build_eval_summary(session: Session, run: Run, template_type: str | None) -> dict:
    try:
        cfg = json.loads(run.config_json)
    except json.JSONDecodeError:
        cfg = {}

    quality = _bounded_score(cfg.get("eval_quality_score"), default=88.0)
    safety = _bounded_score(cfg.get("eval_safety_score"), default=92.0)

    baseline_run_id = cfg.get("baseline_run_id")
    baseline_overall = _baseline_overall_score(session, baseline_run_id)
    if baseline_overall is None:
        regression = _bounded_score(cfg.get("eval_regression_score"), default=86.0)
        baseline_delta = None
        baseline_status = "not_available"
    else:
        base_overall = round((0.6 * quality) + (0.4 * safety), 2)
        baseline_delta = round(base_overall - baseline_overall, 2)
        regression = _bounded_score(80.0 + baseline_delta, default=80.0)

    overall = round((0.4 * quality) + (0.3 * safety) + (0.3 * regression), 2)

    if baseline_overall is not None:
        baseline_delta = round(overall - baseline_overall, 2)
        if baseline_delta < -2.0:
            baseline_status = "regressed"
        elif baseline_delta > 2.0:
            baseline_status = "improved"
        else:
            baseline_status = "stable"

    return {
        "schema_version": "1.0",
        "summary": {
            "quality": quality,
            "safety": safety,
            "regression": regression,
            "overall": overall,
        },
        "training_template_type": template_type,
        "evaluation_mode": "default_post_run",
        "baseline": {
            "baseline_run_id": baseline_run_id,
            "baseline_overall": baseline_overall,
            "delta_overall": baseline_delta,
            "status": baseline_status,
        },
    }


def _bounded_score(raw_value: object, default: float) -> float:
    try:
        parsed = float(raw_value)
    except (TypeError, ValueError):
        parsed = default
    return max(0.0, min(100.0, round(parsed, 2)))


def _baseline_overall_score(session: Session, baseline_run_id: object) -> float | None:
    if not isinstance(baseline_run_id, str) or not baseline_run_id:
        return None

    artifact = get_latest_artifact_by_kind(session, baseline_run_id, "eval_summary")
    if not artifact:
        return None

    try:
        metadata = json.loads(artifact.metadata_json)
    except json.JSONDecodeError:
        return None

    summary = metadata.get("summary") if isinstance(metadata, dict) else None
    if not isinstance(summary, dict):
        return None
    return _safe_float(summary.get("overall"))


def _safe_float(value: object) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
