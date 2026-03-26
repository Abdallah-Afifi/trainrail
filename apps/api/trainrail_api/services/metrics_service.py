from datetime import datetime, timedelta, timezone
from sqlmodel import Session, select

from trainrail_api.models.environment_validation_record import EnvironmentValidationRecord
from trainrail_api.models.run import Run
from trainrail_api.models.run_environment_link import RunEnvironmentLink
from trainrail_api.models.run_event import RunEvent
from trainrail_api.models.run_template_link import RunTemplateLink
from trainrail_api.models.training_template import TrainingTemplate


def get_metrics(session: Session, days: int | None = None) -> dict:
    runs = list(session.exec(select(Run)))
    events = list(session.exec(select(RunEvent)))
    run_environment_links = list(session.exec(select(RunEnvironmentLink)))
    run_template_links = list(session.exec(select(RunTemplateLink)))
    training_templates = list(session.exec(select(TrainingTemplate)))
    environment_validations = list(session.exec(select(EnvironmentValidationRecord)))

    cutoff: datetime | None = None
    if days is not None and days > 0:
        cutoff = _as_naive_utc(datetime.now(timezone.utc) - timedelta(days=days))
        runs = [run for run in runs if _as_naive_utc(run.created_at) >= cutoff]
        events = [event for event in events if _as_naive_utc(event.created_at) >= cutoff]
        run_ids_in_window = {run.id for run in runs}
        run_environment_links = [
            link for link in run_environment_links if link.run_id in run_ids_in_window
        ]
        run_template_links = [
            link for link in run_template_links if link.run_id in run_ids_in_window
        ]
        environment_validations = [
            record
            for record in environment_validations
            if _as_naive_utc(record.validated_at) >= cutoff
        ]

    runs_by_status: dict[str, int] = {}
    failures_by_category: dict[str, int] = {}
    event_counts: dict[str, int] = {}

    for run in runs:
        runs_by_status[run.status] = runs_by_status.get(run.status, 0) + 1
        if run.failure_category:
            failures_by_category[run.failure_category] = (
                failures_by_category.get(run.failure_category, 0) + 1
            )

    for event in events:
        event_counts[event.event_type] = event_counts.get(event.event_type, 0) + 1

    succeeded = runs_by_status.get("succeeded", 0)
    failed = runs_by_status.get("failed", 0)
    terminal_runs = succeeded + failed
    run_success_rate = (succeeded / terminal_runs) if terminal_runs > 0 else None

    runs_with_retry = len({event.run_id for event in events if event.event_type == "retry_scheduled"})
    retry_rate = (runs_with_retry / len(runs)) if runs else None

    top_failure_categories = sorted(
        failures_by_category.items(), key=lambda item: item[1], reverse=True
    )[:3]

    created_by_run: dict[str, datetime] = {}
    first_signal_by_run: dict[str, datetime] = {}
    for event in events:
        if event.event_type == "run_created" and event.run_id not in created_by_run:
            created_by_run[event.run_id] = event.created_at
        if event.event_type in {"retry_scheduled", "run_failed"}:
            prior = first_signal_by_run.get(event.run_id)
            if prior is None or event.created_at < prior:
                first_signal_by_run[event.run_id] = event.created_at

    diagnosis_samples_ms: list[int] = []
    for run_id, started_at in created_by_run.items():
        signaled_at = first_signal_by_run.get(run_id)
        if signaled_at is None:
            continue
        delta_ms = int((signaled_at - started_at).total_seconds() * 1000)
        diagnosis_samples_ms.append(max(0, delta_ms))

    mean_time_to_diagnosis_ms = (
        int(sum(diagnosis_samples_ms) / len(diagnosis_samples_ms))
        if diagnosis_samples_ms
        else None
    )

    validated_versions = {
        record.environment_profile_version_id
        for record in environment_validations
        if record.result == "pass"
    }
    runs_with_environment_profile = len(run_environment_links)
    runs_with_validated_environment_profile = len(
        [
            link
            for link in run_environment_links
            if link.environment_profile_version_id in validated_versions
        ]
    )
    validated_environment_profile_adoption_rate = (
        (runs_with_validated_environment_profile / runs_with_environment_profile)
        if runs_with_environment_profile > 0
        else None
    )
    failed_environment_validations = len(
        [record for record in environment_validations if record.result == "fail"]
    )

    template_type_by_id = {template.id: template.template_type for template in training_templates}
    template_type_by_run_id = {
        link.run_id: template_type_by_id.get(link.training_template_id, "unknown")
        for link in run_template_links
    }
    runs_by_template_type: dict[str, int] = {}
    template_reliability: dict[str, dict] = {}
    failures_by_template_type: dict[str, dict[str, int]] = {}

    for run in runs:
        template_type = template_type_by_run_id.get(run.id, "untemplated")
        runs_by_template_type[template_type] = runs_by_template_type.get(template_type, 0) + 1

        if template_type not in template_reliability:
            template_reliability[template_type] = {
                "total_runs": 0,
                "succeeded": 0,
                "failed": 0,
                "run_success_rate": None,
            }
        template_reliability[template_type]["total_runs"] += 1
        if run.status == "succeeded":
            template_reliability[template_type]["succeeded"] += 1
        elif run.status == "failed":
            template_reliability[template_type]["failed"] += 1

        if run.failure_category:
            if template_type not in failures_by_template_type:
                failures_by_template_type[template_type] = {}
            failures_by_template_type[template_type][run.failure_category] = (
                failures_by_template_type[template_type].get(run.failure_category, 0) + 1
            )

    for template_type, stats in template_reliability.items():
        terminal = stats["succeeded"] + stats["failed"]
        stats["run_success_rate"] = (stats["succeeded"] / terminal) if terminal > 0 else None

    return {
        "window_days": days,
        "total_runs": len(runs),
        "runs_by_status": runs_by_status,
        "failures_by_category": failures_by_category,
        "events_by_type": event_counts,
        "kpis": {
            "run_success_rate": run_success_rate,
            "retry_rate": retry_rate,
            "top_failure_categories": [
                {"category": category, "count": count}
                for category, count in top_failure_categories
            ],
            "mean_time_to_diagnosis_ms": mean_time_to_diagnosis_ms,
            "validated_environment_profile_adoption_rate": validated_environment_profile_adoption_rate,
        },
        "retry_metrics": {
            "scheduled_retries": event_counts.get("retry_scheduled", 0),
            "attempts_started": event_counts.get("attempt_started", 0),
        },
        "environment_metrics": {
            "runs_with_environment_profile": runs_with_environment_profile,
            "runs_with_validated_environment_profile": runs_with_validated_environment_profile,
            "failed_environment_validations": failed_environment_validations,
        },
        "template_metrics": {
            "runs_by_template_type": runs_by_template_type,
            "reliability_by_template_type": template_reliability,
            "failures_by_template_type": failures_by_template_type,
        },
    }


def _as_naive_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)
