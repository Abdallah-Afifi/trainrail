# Trainrail Post-Phase-2 Roadmap

## Assumption

This roadmap assumes all Phase 2 milestones and vision tracks are complete, including:
- DatasetOps foundation.
- Environment profiles, validations, and profile-aware launch policy.
- Multi-template training abstraction and pluggable executor adapters.
- Template-level and failure-class reliability metrics.

Goal after Phase 2: evolve Trainrail from a reliability-first pilot system into an enterprise-ready training platform that scales across teams, infrastructure, and governance boundaries.

## Product Outcome Targets

- Support multi-team production usage with tenancy, RBAC, and policy controls.
- Expand execution beyond local and container into cluster and managed compute backends.
- Make reliability operations proactive through SLOs, drift monitoring, and auto-remediation.
- Close train-to-release lifecycle with model registry and promotion workflows.
- Provide cost visibility and chargeback readiness for organization-scale adoption.

## Phase 3 (Enterprise Readiness, Weeks 1-8)

### Feature Group A: Multi-Tenant Workspaces and Access Control

#### Scope
- Workspaces (org/project separation).
- Role-based access control (admin, maintainer, operator, viewer).
- Scoped API keys and per-workspace quotas.
- Audit logs for sensitive operations.

#### API and Data Additions
- `POST /workspaces`
- `GET /workspaces/{workspace_id}`
- `POST /workspaces/{workspace_id}/members`
- `POST /workspaces/{workspace_id}/api-keys`
- `GET /workspaces/{workspace_id}/audit-log`

Models:
- `Workspace`
- `WorkspaceMember`
- `WorkspaceApiKey`
- `AuditLogEntry`

#### Success Metrics
- `>= 90%` of pilot production runs are workspace-scoped.
- Zero unauthorized cross-workspace reads in test and pilot logs.

### Feature Group B: Policy-as-Code Governance

#### Scope
- Policy documents controlling launch and promotion behavior.
- Rule types: allowed model families, max budget, required eval gates, required profile validation freshness.
- Explainable policy violation responses.

#### API and Data Additions
- `POST /workspaces/{workspace_id}/policies`
- `GET /workspaces/{workspace_id}/policies`
- `POST /runs/validate-policy`

Policy evaluation output:
- `status: pass|fail|warn`
- `violations[]` with rule ID and human-readable remediation guidance.

#### Success Metrics
- `>= 95%` of policy violations return deterministic, actionable reasons.
- Budget and compliance policy breach incidents reduced by `>= 50%`.

### Feature Group C: Integrations Hub (MLOps Ecosystem)

#### Scope
- Outbound integrations to W&B, MLflow, HF Hub, object storage, Slack, Jira, PagerDuty.
- Standardized integration event hooks for run lifecycle transitions.

#### API and Data Additions
- `POST /integrations`
- `GET /integrations`
- `POST /integrations/{integration_id}/test`
- `POST /webhooks/run-events`

#### Success Metrics
- `>= 70%` of pilot teams connect at least one tracking integration.
- Mean manual copy/paste of run metadata reduced by `>= 60%`.

### Feature Group D: Reliability SLO Dashboard

#### Scope
- SLOs for run success rate, p95 time-to-first-success, diagnosis latency, and error budget burn.
- Windowed views by template type, executor backend, environment profile, and workspace.

#### API and Data Additions
- `GET /slo`
- `GET /slo/error-budget`
- `GET /slo/dimensions`

#### Success Metrics
- SLO status available for all active workspaces.
- Weekly operations review driven from SLO dashboard in all pilot orgs.

## Phase 4 (Scale and Autonomy, Weeks 9-16)

### Feature Group E: Cluster and Managed Execution Connectors

#### Scope
- Executor adapters for Kubernetes jobs, Slurm, Ray, and at least one managed cloud training backend.
- Uniform run lifecycle semantics across all connectors.

#### API and Data Additions
- Extend `executor_backend` enum and backend-specific config schema.
- `POST /executors/{backend}/validate-config`

#### Success Metrics
- `>= 80%` of non-local runs execute on cluster or managed connectors.
- Backend-specific contract failures reduced by `>= 50%` after compatibility hardening.

### Feature Group F: Model Registry and Promotion Pipeline

#### Scope
- Register model artifacts with semantic versions and lineage pointers.
- Promotion states with approval gates (`candidate`, `approved`, `rejected`, `deprecated`).
- Model-level changelog and decision history.

#### API and Data Additions
- `POST /models`
- `POST /models/{model_id}/versions`
- `POST /models/versions/{version_id}/promote`
- `GET /models/versions/{version_id}/lineage`

#### Success Metrics
- `>= 90%` of promoted models have complete lineage and eval artifacts attached.
- Median promotion cycle time reduced by `>= 30%`.

### Feature Group G: Continuous Evaluation and Drift Monitoring

#### Scope
- Scheduled re-evaluations against baseline suites.
- Regression and drift alerts tied to prior approved model versions.
- Automated quality trend storage and report generation.

#### API and Data Additions
- `POST /evaluations/schedules`
- `GET /models/versions/{version_id}/drift`
- `GET /evaluations/history`

#### Success Metrics
- `>= 95%` of approved model versions have recurring evaluation schedules.
- Regression detection lead time improved by `>= 40%`.

### Feature Group H: Auto-Remediation and Self-Healing

#### Scope
- Retry policy library by failure class.
- Automatic fallback profile selection for infrastructure or compatibility failures.
- Controlled parameter downshift on OOM-like failures.

#### API and Data Additions
- `POST /runs/{run_id}/remediation-plan`
- `GET /runs/{run_id}/remediation-history`

#### Success Metrics
- Terminal failures reduced by `>= 25%` via automatic remediation paths.
- MTTR reduced by `>= 35%` for remediable failure classes.

### Feature Group I: Cost Metering and Chargeback

#### Scope
- Team-level and workspace-level usage metering by GPU-hours, wall-clock, and storage.
- Budget tracking and forecast alerts.
- Exportable reports for finance and internal chargeback.

#### API and Data Additions
- `GET /costs/summary`
- `GET /costs/workspaces/{workspace_id}`
- `GET /costs/export`

#### Success Metrics
- `>= 95%` of runs have complete cost attribution fields.
- Budget overrun incidents reduced by `>= 50%`.

## Cross-Cutting Architecture Requirements

- Keep one normalized event schema across backends and templates.
- Preserve immutable lineage links for dataset, environment, template, run, and model version.
- Enforce idempotency keys for create and promote operations.
- Add migration-safe versioning for all new schemas and policy documents.
- Maintain backward-compatible API evolution where feasible.

## Delivery Sequence

1. Phase 3 Wave 1 (Weeks 1-4): Multi-tenancy, RBAC, policy-as-code.
2. Phase 3 Wave 2 (Weeks 5-8): Integrations hub, SLO dashboard.
3. Phase 4 Wave 1 (Weeks 9-12): Cluster connectors, model registry.
4. Phase 4 Wave 2 (Weeks 13-16): Continuous eval, auto-remediation, cost/chargeback.

## Exit Criteria for Post-Phase-2 Success

- Trainrail operates as a workspace-aware multi-team platform with enforced governance.
- Cluster and managed execution are first-class and stable under shared run contracts.
- Model promotion is traceable, policy-gated, and backed by recurring evaluation.
- Reliability operations shift from reactive triage to SLO-managed and partially autonomous remediation.
- Finance and platform teams can attribute and control training spend per workspace.

## Initial Test Plan Additions

- `tests/test_workspaces_api.py`: workspace CRUD, membership, and isolation checks.
- `tests/test_rbac_authz.py`: role enforcement and forbidden action coverage.
- `tests/test_policy_engine.py`: policy evaluation determinism and violation details.
- `tests/test_integrations_webhooks.py`: integration connectivity and event delivery.
- `tests/test_slo_metrics_api.py`: SLO computation and error budget windows.
- `tests/test_executor_connectors.py`: backend-specific schema and lifecycle consistency.
- `tests/test_model_registry_api.py`: versioning, promotion transitions, and lineage integrity.
- `tests/test_continuous_eval.py`: schedule execution and regression alerting.
- `tests/test_auto_remediation.py`: retry/fallback behavior by failure class.
- `tests/test_cost_metering_api.py`: attribution correctness and export integrity.
