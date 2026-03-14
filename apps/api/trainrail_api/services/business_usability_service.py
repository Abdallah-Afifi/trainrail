import json
from datetime import datetime, timezone

from sqlmodel import Session, select

from trainrail_api.models.dataset_version import DatasetVersion
from trainrail_api.models.decision_log_entry import DecisionLogEntry
from trainrail_api.models.eval_job import EvalJob
from trainrail_api.models.run import Run
from trainrail_api.models.run_annotation import RunAnnotation
from trainrail_api.models.run_approval_gate import RunApprovalGate
from trainrail_api.models.run_budget_policy import RunBudgetPolicy
from trainrail_api.models.run_cost_estimate import RunCostEstimate
from trainrail_api.models.run_stop_loss_record import RunStopLossRecord
from trainrail_api.schemas.runs import (
    CheaperEquivalentConfig,
    DecisionLogEntryResponse,
    RunAnnotationCreateRequest,
    RunAnnotationResponse,
    RunApprovalDecisionRequest,
    RunApprovalGateRequest,
    RunApprovalGateResponse,
    RunBudgetPolicyResponse,
    RunBudgetPolicyUpsertRequest,
    RunEstimateRequest,
    RunEstimateResponse,
    RunGuardrailCheckResponse,
    RunStopLossRequest,
    RunStopLossResponse,
)
from trainrail_api.services.run_event_service import record_run_event
from trainrail_api.services.queue_service import enqueue_run

_VALID_ROLES = {"viewer", "editor", "approver", "admin"}

_TEMPLATE_BASE_MINUTES = {
    "sft": 30.0,
    "dpo": 55.0,
    "preference_optimization": 70.0,
}

_HARDWARE_HOURLY_COST = {
    "development": 0.8,
    "testing": 2.2,
    "production": 6.5,
}


def upsert_budget_policy(
    session: Session,
    payload: RunBudgetPolicyUpsertRequest,
) -> RunBudgetPolicyResponse:
    existing = session.exec(
        select(RunBudgetPolicy).where(RunBudgetPolicy.org_id == payload.org_id)
    ).first()

    now = datetime.now(timezone.utc)
    if existing:
        existing.max_cost_usd = payload.max_cost_usd
        existing.max_duration_minutes = payload.max_duration_minutes
        existing.enforcement_mode = payload.enforcement_mode
        existing.updated_at = now
        session.add(existing)
        session.commit()
        session.refresh(existing)
        policy = existing
    else:
        policy = RunBudgetPolicy(
            org_id=payload.org_id,
            max_cost_usd=payload.max_cost_usd,
            max_duration_minutes=payload.max_duration_minutes,
            enforcement_mode=payload.enforcement_mode,
            updated_at=now,
        )
        session.add(policy)
        session.commit()
        session.refresh(policy)

    _record_decision_log(
        session,
        entity_type="run_budget_policy",
        entity_id=policy.id,
        action="upsert",
        actor_role="admin",
        notes=f"Policy updated for org={policy.org_id}",
    )

    return RunBudgetPolicyResponse(
        policy_id=policy.id,
        org_id=policy.org_id,
        max_cost_usd=policy.max_cost_usd,
        max_duration_minutes=policy.max_duration_minutes,
        enforcement_mode=policy.enforcement_mode,
        updated_at=policy.updated_at,
    )


def estimate_run(session: Session, payload: RunEstimateRequest) -> RunEstimateResponse:
    dataset_version = session.exec(
        select(DatasetVersion).where(DatasetVersion.id == payload.dataset_version_id)
    ).first()
    if not dataset_version:
        raise ValueError("Dataset version not found")

    model_family = _model_family(payload.model_name)
    hardware_tier = _hardware_tier(payload.compute_target)

    dataset_factor = max(0.5, min(8.0, (dataset_version.row_count or 1) / 10_000))
    model_factor = _model_scale_factor(payload.model_name)
    template_base = _TEMPLATE_BASE_MINUTES.get(payload.template_type, 45.0)
    strategy_factor = _trainer_factor(payload.trainer)

    estimated_minutes = round(template_base * dataset_factor * model_factor * strategy_factor, 2)
    hourly_cost = _HARDWARE_HOURLY_COST[hardware_tier]
    estimated_cost_usd = round((estimated_minutes / 60.0) * hourly_cost, 2)

    historical_samples = len(
        list(
            session.exec(
                select(RunCostEstimate)
                .where(RunCostEstimate.model_family == model_family)
                .where(RunCostEstimate.template_type == payload.template_type)
            )
        )
    )
    confidence = 0.5 if historical_samples < 3 else min(0.95, 0.65 + (historical_samples / 100.0))

    cheaper_equivalents = _cheaper_equivalents(
        payload=payload,
        estimated_minutes=estimated_minutes,
        estimated_cost_usd=estimated_cost_usd,
        hardware_tier=hardware_tier,
    )

    session.add(
        RunCostEstimate(
            run_id=None,
            org_id=payload.org_id,
            model_family=model_family,
            template_type=payload.template_type,
            dataset_size=dataset_version.row_count or 0,
            hardware_tier=hardware_tier,
            estimated_minutes=estimated_minutes,
            estimated_cost_usd=estimated_cost_usd,
            confidence=round(confidence, 2),
            inputs_snapshot_json=json.dumps(payload.model_dump(), sort_keys=True),
        )
    )
    session.commit()

    return RunEstimateResponse(
        model_family=model_family,
        template_type=payload.template_type,
        hardware_tier=hardware_tier,
        estimated_minutes=estimated_minutes,
        estimated_cost_usd=estimated_cost_usd,
        confidence=round(confidence, 2),
        cheaper_equivalents=cheaper_equivalents,
    )


def check_budget_guardrails(
    session: Session,
    payload: RunEstimateRequest,
) -> RunGuardrailCheckResponse:
    estimate = estimate_run(session, payload)
    policy = session.exec(
        select(RunBudgetPolicy).where(RunBudgetPolicy.org_id == payload.org_id)
    ).first()

    reasons: list[str] = []
    result = "pass"
    if policy:
        over_cost = policy.max_cost_usd is not None and estimate.estimated_cost_usd > policy.max_cost_usd
        over_duration = (
            policy.max_duration_minutes is not None
            and estimate.estimated_minutes > policy.max_duration_minutes
        )
        if over_cost:
            reasons.append(
                f"Estimated cost ${estimate.estimated_cost_usd} exceeds max ${policy.max_cost_usd}"
            )
        if over_duration:
            reasons.append(
                f"Estimated duration {estimate.estimated_minutes}m exceeds max {policy.max_duration_minutes}m"
            )

        if reasons:
            result = "block" if policy.enforcement_mode == "block" else "warn"

    return RunGuardrailCheckResponse(result=result, reasons=reasons, estimate=estimate)


def create_approval_gate(
    session: Session,
    run_id: str,
    payload: RunApprovalGateRequest,
) -> RunApprovalGateResponse:
    _ensure_valid_role(payload.actor_role)

    run = session.exec(select(Run).where(Run.id == run_id)).first()
    if not run:
        raise ValueError("Run not found")

    gate = session.exec(select(RunApprovalGate).where(RunApprovalGate.run_id == run_id)).first()
    if gate:
        gate.required_roles_json = json.dumps(payload.required_roles, sort_keys=True)
        gate.status = "pending"
        gate.decision_comment = payload.notes
        gate.decided_by_role = None
        gate.decided_at = None
        session.add(gate)
    else:
        gate = RunApprovalGate(
            run_id=run_id,
            required_roles_json=json.dumps(payload.required_roles, sort_keys=True),
            status="pending",
            decision_comment=payload.notes,
        )
        session.add(gate)

    _record_decision_log(
        session,
        entity_type="run",
        entity_id=run_id,
        action="approval_gate_set",
        actor_role=payload.actor_role,
        notes=payload.notes,
    )
    record_run_event(
        session,
        run_id=run_id,
        event_type="approval_gate_set",
        status=run.status,
        message="Run approval gate configured",
        metadata={"required_roles": payload.required_roles},
    )
    session.commit()
    session.refresh(gate)

    return _to_gate_response(gate)


def decide_approval_gate(
    session: Session,
    run_id: str,
    payload: RunApprovalDecisionRequest,
) -> RunApprovalGateResponse:
    _ensure_valid_role(payload.actor_role)

    gate = session.exec(select(RunApprovalGate).where(RunApprovalGate.run_id == run_id)).first()
    if not gate:
        raise ValueError("Approval gate not found for run")

    required_roles = _json_list(gate.required_roles_json)
    if payload.actor_role not in required_roles and payload.actor_role != "admin":
        raise ValueError("Actor role is not allowed to approve/reject this run")

    gate.status = payload.decision
    gate.decision_comment = payload.comment
    gate.decided_by_role = payload.actor_role
    gate.decided_at = datetime.now(timezone.utc)
    session.add(gate)

    _record_decision_log(
        session,
        entity_type="run",
        entity_id=run_id,
        action=payload.decision,
        actor_role=payload.actor_role,
        notes=payload.comment,
    )

    run = session.exec(select(Run).where(Run.id == run_id)).first()
    if run:
        if payload.decision == "approved" and run.status == "pending_approval":
            run.status = "queued"
            session.add(run)
            enqueue_run(run.id)
            record_run_event(
                session,
                run_id=run_id,
                event_type="status_transition",
                status=run.status,
                message="Run moved to queued after approval",
            )

        record_run_event(
            session,
            run_id=run_id,
            event_type="run_approval_decision",
            status=run.status,
            message=f"Run {payload.decision}",
            metadata={"actor_role": payload.actor_role, "comment": payload.comment},
        )

    session.commit()
    session.refresh(gate)
    return _to_gate_response(gate)


def add_run_annotation(
    session: Session,
    run_id: str,
    payload: RunAnnotationCreateRequest,
) -> RunAnnotationResponse:
    _ensure_valid_role(payload.author_role)
    if payload.author_role == "viewer":
        raise ValueError("Viewer role cannot add annotations")

    run = session.exec(select(Run).where(Run.id == run_id)).first()
    if not run:
        raise ValueError("Run not found")

    annotation = RunAnnotation(
        run_id=run_id,
        message=payload.message,
        author_role=payload.author_role,
    )
    session.add(annotation)

    _record_decision_log(
        session,
        entity_type="run",
        entity_id=run_id,
        action="annotate",
        actor_role=payload.author_role,
        notes=payload.message,
    )
    record_run_event(
        session,
        run_id=run_id,
        event_type="run_annotation_added",
        status=run.status,
        message="Run annotation added",
        metadata={"author_role": payload.author_role},
    )
    session.commit()
    session.refresh(annotation)

    return RunAnnotationResponse(
        annotation_id=annotation.id,
        run_id=annotation.run_id,
        message=annotation.message,
        author_role=annotation.author_role,
        created_at=annotation.created_at,
    )


def list_run_annotations(session: Session, run_id: str) -> list[RunAnnotationResponse]:
    items = list(
        session.exec(
            select(RunAnnotation)
            .where(RunAnnotation.run_id == run_id)
            .order_by(RunAnnotation.created_at.desc())
        )
    )
    return [
        RunAnnotationResponse(
            annotation_id=item.id,
            run_id=item.run_id,
            message=item.message,
            author_role=item.author_role,
            created_at=item.created_at,
        )
        for item in items
    ]


def list_decision_logs(
    session: Session,
    entity_type: str,
    entity_id: str,
) -> list[DecisionLogEntryResponse]:
    logs = list(
        session.exec(
            select(DecisionLogEntry)
            .where(DecisionLogEntry.entity_type == entity_type)
            .where(DecisionLogEntry.entity_id == entity_id)
            .order_by(DecisionLogEntry.created_at.desc())
        )
    )
    return [
        DecisionLogEntryResponse(
            entry_id=item.id,
            entity_type=item.entity_type,
            entity_id=item.entity_id,
            action=item.action,
            actor_role=item.actor_role,
            notes=item.notes,
            created_at=item.created_at,
        )
        for item in logs
    ]


def stop_loss_run(
    session: Session,
    run_id: str,
    payload: RunStopLossRequest,
) -> RunStopLossResponse:
    run = session.exec(select(Run).where(Run.id == run_id)).first()
    if not run:
        raise ValueError("Run not found")

    if run.status in {"succeeded", "failed"}:
        return RunStopLossResponse(
            run_id=run_id,
            stopped=False,
            stop_reason="Run already terminal",
            threshold_exceeded=payload.threshold_exceeded,
            actual_cost_usd=None,
            actual_duration_minutes=None,
        )

    actual_duration_minutes = 0.0
    actual_cost_usd = None

    run.status = "failed"
    run.failure_category = "stop_loss"
    run.suggested_fix = payload.reason
    session.add(run)

    record = RunStopLossRecord(
        run_id=run_id,
        stop_reason=payload.reason,
        threshold_exceeded=payload.threshold_exceeded,
        actual_cost_usd=actual_cost_usd,
        actual_duration_minutes=actual_duration_minutes,
        triggered_by=payload.actor_role,
    )
    session.add(record)

    _record_decision_log(
        session,
        entity_type="run",
        entity_id=run_id,
        action="stop_loss",
        actor_role=payload.actor_role,
        notes=payload.reason,
    )
    record_run_event(
        session,
        run_id=run_id,
        event_type="run_stop_loss_triggered",
        status=run.status,
        message=payload.reason,
        metadata={"threshold_exceeded": payload.threshold_exceeded},
    )
    session.commit()

    return RunStopLossResponse(
        run_id=run_id,
        stopped=True,
        stop_reason=payload.reason,
        threshold_exceeded=payload.threshold_exceeded,
        actual_cost_usd=actual_cost_usd,
        actual_duration_minutes=actual_duration_minutes,
    )


def is_run_approved_for_execution(session: Session, run_id: str) -> bool:
    gate = session.exec(select(RunApprovalGate).where(RunApprovalGate.run_id == run_id)).first()
    if not gate:
        return True
    return gate.status == "approved"


def _record_decision_log(
    session: Session,
    entity_type: str,
    entity_id: str,
    action: str,
    actor_role: str,
    notes: str | None,
) -> None:
    session.add(
        DecisionLogEntry(
            entity_type=entity_type,
            entity_id=entity_id,
            action=action,
            actor_role=actor_role,
            notes=notes,
        )
    )


def _to_gate_response(gate: RunApprovalGate) -> RunApprovalGateResponse:
    return RunApprovalGateResponse(
        run_id=gate.run_id,
        status=gate.status,
        required_roles=_json_list(gate.required_roles_json),
        decided_by_role=gate.decided_by_role,
        decision_comment=gate.decision_comment,
        decided_at=gate.decided_at,
    )


def _json_list(raw: str) -> list[str]:
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if not isinstance(parsed, list):
        return []
    return [str(item) for item in parsed]


def _ensure_valid_role(role: str) -> None:
    if role not in _VALID_ROLES:
        raise ValueError(f"Invalid role '{role}'")


def _model_family(model_name: str) -> str:
    if "/" in model_name:
        return model_name.split("/", 1)[1].lower()
    return model_name.lower()


def _model_scale_factor(model_name: str) -> float:
    lower = model_name.lower()
    if "70b" in lower:
        return 4.5
    if "34b" in lower:
        return 3.0
    if "13b" in lower:
        return 2.0
    if "8b" in lower or "7b" in lower:
        return 1.2
    return 1.0


def _trainer_factor(trainer: str) -> float:
    normalized = trainer.lower()
    if "dpo" in normalized:
        return 1.5
    if "preference" in normalized or "orpo" in normalized:
        return 1.7
    if "qlora" in normalized:
        return 0.8
    return 1.0


def _hardware_tier(compute_target: str) -> str:
    lower = compute_target.lower()
    if "local" in lower or "dev" in lower:
        return "development"
    if "cluster" in lower or "distributed" in lower or "prod" in lower:
        return "production"
    return "testing"


def _cheaper_equivalents(
    payload: RunEstimateRequest,
    estimated_minutes: float,
    estimated_cost_usd: float,
    hardware_tier: str,
) -> list[CheaperEquivalentConfig]:
    results: list[CheaperEquivalentConfig] = []

    if hardware_tier == "production":
        cheaper_cost = round(estimated_cost_usd * 0.6, 2)
        cheaper_minutes = round(estimated_minutes * 1.25, 2)
        savings = round(((estimated_cost_usd - cheaper_cost) / estimated_cost_usd) * 100.0, 2)
        results.append(
            CheaperEquivalentConfig(
                label="Downgrade to testing hardware tier",
                config_overrides={"compute_target": "aws-us-east-1-testing"},
                estimated_minutes=cheaper_minutes,
                estimated_cost_usd=cheaper_cost,
                savings_percent=savings,
                tradeoff_note="Longer runtime but lower hourly cost",
            )
        )

    if "full" in payload.trainer.lower():
        cheaper_cost = round(estimated_cost_usd * 0.5, 2)
        cheaper_minutes = round(estimated_minutes * 1.1, 2)
        savings = round(((estimated_cost_usd - cheaper_cost) / estimated_cost_usd) * 100.0, 2)
        results.append(
            CheaperEquivalentConfig(
                label="Switch trainer to qlora-sft",
                config_overrides={"trainer": "qlora-sft"},
                estimated_minutes=cheaper_minutes,
                estimated_cost_usd=cheaper_cost,
                savings_percent=savings,
                tradeoff_note="Lower GPU memory and cost, slightly different training behavior",
            )
        )

    cheaper_cost = round(estimated_cost_usd * 0.85, 2)
    cheaper_minutes = round(estimated_minutes * 0.95, 2)
    savings = round(((estimated_cost_usd - cheaper_cost) / estimated_cost_usd) * 100.0, 2)
    results.append(
        CheaperEquivalentConfig(
            label="Reduce epochs and batch size",
            config_overrides={"epochs": 1, "batch_size": 2},
            estimated_minutes=cheaper_minutes,
            estimated_cost_usd=cheaper_cost,
            savings_percent=savings,
            tradeoff_note="Lower cost and faster completion, possible quality tradeoff",
        )
    )

    return results[:3]


def check_run_promotion_readiness(session: Session, run_id: str) -> dict:
    """Check if run can be promoted based on evaluation and approval gates.
    
    Args:
        session: Database session
        run_id: Run ID to check
        
    Returns:
        Dict with promotion readiness status and blockers
    """
    run = session.get(Run, run_id)
    if not run:
        return {
            "run_id": run_id,
            "ready_for_promotion": False,
            "checks": {},
            "blockers": ["Run not found"],
        }
    
    checks = {
        "run_succeeded": run.status == "succeeded",
        "eval_passed": not getattr(run, "promotion_blocked", False),
        "approval_granted": True,
        "cost_within_budget": True,
        "all_gates_passed": True,
    }
    
    blockers = []
    
    if not checks["run_succeeded"]:
        blockers.append(f"Run status is {run.status}; must be succeeded")

    # Check eval gate
    if getattr(run, 'promotion_blocked', False):
        checks["eval_passed"] = False
        reason = getattr(run, 'promotion_blocked_reason', "Eval thresholds not met")
        blockers.append(f"Eval gate: {reason}")
    elif getattr(run, "eval_job_id", None) is not None:
        eval_job = session.get(EvalJob, run.eval_job_id)
        if eval_job is None:
            checks["eval_passed"] = False
            blockers.append("Eval gate: linked eval job not found")
        elif eval_job.status != "succeeded":
            checks["eval_passed"] = False
            blockers.append(f"Eval gate: eval status is {eval_job.status}")
        elif not eval_job.thresholds_met:
            checks["eval_passed"] = False
            blockers.append("Eval gate: thresholds not met")
    
    # Check approval gates
    approval_gates = session.exec(
        select(RunApprovalGate).where(RunApprovalGate.run_id == run_id)
    ).all()
    
    if approval_gates:
        not_approved_gates = [g for g in approval_gates if g.status != "approved"]
        if not_approved_gates:
            checks["approval_granted"] = False
            statuses = sorted({g.status for g in not_approved_gates})
            blockers.append(
                "Approval gate not satisfied: " + ", ".join(statuses)
            )
    
    # Check budget policies
    latest_estimate = session.exec(
        select(RunCostEstimate)
        .where(RunCostEstimate.run_id == run_id)
        .order_by(RunCostEstimate.created_at.desc())
    ).first()
    if latest_estimate:
        policy = session.exec(
            select(RunBudgetPolicy).where(RunBudgetPolicy.org_id == latest_estimate.org_id)
        ).first()
        if (
            policy
            and policy.max_cost_usd is not None
            and latest_estimate.estimated_cost_usd > policy.max_cost_usd
        ):
            checks["cost_within_budget"] = False
            blockers.append(
                f"Budget exceeded: ${latest_estimate.estimated_cost_usd} > ${policy.max_cost_usd}"
            )
    
    checks["all_gates_passed"] = all(checks.values())
    
    return {
        "run_id": run_id,
        "ready_for_promotion": checks["all_gates_passed"],
        "checks": checks,
        "blockers": blockers,
    }
