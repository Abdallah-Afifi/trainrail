# Trainrail Platform Status and Feature Scenarios

Last updated: 2026-03-14

## Executive Summary

Trainrail is currently a broad, API-first reliability and workflow platform for post-training operations, not just a narrow run launcher.

Current measured platform signals:
- API endpoints: 67 (`apps/api/trainrail_api/routers/*.py`)
- Test modules: 25 (`tests/test_*.py`)
- Full-suite status: 180 tests passing locally (latest run in this workspace)
- Full platform demo status: 93/93 steps passed
- Latest verified demo artifact: `artifacts/demo_runs/full_demo_20260314T143502Z_platformfull/report.json`

The platform now supports end-to-end training lifecycle coverage:
- dataset readiness and quality
- environment profiling, validation, recommendation, drift analysis
- template contracts and promotion states
- run launch and run lifecycle controls
- eval jobs and threshold gating
- triage/diagnosis recommendations
- collaboration controls (approval gates, decisions, annotations, workspaces)
- lineage and metrics snapshots

## What The Platform Can Do Today

### 1) DatasetOps and Readiness

Capabilities:
- Create/list datasets
- Create/list/get dataset versions
- Attach dataset quality reports
- Retrieve readiness score and recommendation

Evidence:
- Router: `apps/api/trainrail_api/routers/datasets.py`
- Services: `apps/api/trainrail_api/services/dataset_service.py`
- Tests: `tests/test_datasets_api.py`, `tests/test_one_click_training_api.py`

Operational outcome:
- runs can be tied to immutable dataset versions and quality metadata for traceability and readiness checks.

### 2) Environment Layer and Compatibility

Capabilities:
- Create/list profiles and profile versions
- Validate environment versions with compatibility checks
- Query validation history and summary
- Recommend environment presets
- Analyze profile drift
- Manage environment profile promotion state

Evidence:
- Router: `apps/api/trainrail_api/routers/environments.py`
- Services: `apps/api/trainrail_api/services/environment_service.py`, `apps/api/trainrail_api/services/environment_recommender.py`
- Tests: `tests/test_environments_api.py`, `tests/test_environment_abstraction_layer.py`

Operational outcome:
- teams can standardize and gate runs on validated runtime profiles, reducing environment mismatch failures.

### 3) Templates and Contract Validation

Capabilities:
- Create/list/get training templates
- Bootstrap default recipes
- Validate run contract against template requirements
- Template promotion/deprecation with role constraints

Evidence:
- Router: `apps/api/trainrail_api/routers/templates.py`
- Services: `apps/api/trainrail_api/services/template_service.py`, `apps/api/trainrail_api/services/template_contracts.py`
- Tests: `tests/test_templates_api.py`, `tests/test_business_usability_workflows.py`

Operational outcome:
- templated workflows remain consistent and enforce required config keys before execution.

### 4) Run Lifecycle and Controls

Capabilities:
- Create/get runs and inspect events
- Clone runs and compare runs
- Promote runs with threshold logic
- Config recommendation, dry-run validation, precheck, quick launch
- Budget policy, estimate, and guardrail check
- Stop-loss controls

Evidence:
- Router: `apps/api/trainrail_api/routers/runs.py`
- Services: `apps/api/trainrail_api/services/runs_service.py`, `apps/api/trainrail_api/services/precheck_service.py`, `apps/api/trainrail_api/services/business_usability_service.py`
- Tests: `tests/test_runs_api.py`, `tests/test_one_click_training_api.py`, `tests/test_business_usability_workflows.py`

Operational outcome:
- users can go from goal-driven launch to controlled execution with safety and cost guardrails.

### 5) Evaluation, Triage, and Reliability Intelligence

Capabilities:
- Create/get/update/list eval jobs and check thresholds
- Diagnose run failures and return remediation guidance
- Track failure category and source context in run status

Evidence:
- Router: `apps/api/trainrail_api/routers/eval_jobs.py`
- Services: `apps/api/trainrail_api/services/eval_service.py`, `apps/api/trainrail_api/services/failure_classifier.py`
- Tests: `tests/test_failure_classifier.py`, `tests/test_feature5_unified_training_ux.py`

Operational outcome:
- quality gating and failure triage are now first-class APIs instead of ad-hoc logs.

### 6) Collaboration Layer

Capabilities:
- Create/list/get workspaces with role-based members
- Create approval gates
- Decide/approve/reject runs via role-aware endpoints
- Add annotations and retrieve decision logs
- Check promotion readiness from gates + eval + budget context

Evidence:
- Routers: `apps/api/trainrail_api/routers/workspaces.py`, `apps/api/trainrail_api/routers/runs.py`
- Services: `apps/api/trainrail_api/services/collaboration_service.py`, `apps/api/trainrail_api/services/business_usability_service.py`
- Tests: `tests/test_business_usability_workflows.py`

Operational outcome:
- multi-role team controls are integrated into run governance and promotion decisions.

### 7) Lineage, Artifacts, and Metrics

Capabilities:
- Retrieve lineage and run artifacts
- Aggregate metrics
- Create/list/get metrics snapshots and baselines
- Track template and reliability signals over windows

Evidence:
- Routers: `apps/api/trainrail_api/routers/lineage.py`, `apps/api/trainrail_api/routers/metrics.py`
- Services: `apps/api/trainrail_api/services/lineage_service.py`, `apps/api/trainrail_api/services/metrics_service.py`, `apps/api/trainrail_api/services/metrics_scheduler.py`
- Tests: `tests/test_lineage_artifacts.py`, `tests/test_metrics_api.py`

Operational outcome:
- operators can analyze reliability trends and audit run provenance.

## Platform Status by Maturity

### Production-leaning (implemented + broad test coverage)
- API key security and request/error envelopes
- dataset/environment/template/run core APIs
- worker execution pipeline with synthetic/container backends
- metrics and lineage core functions

### Advanced workflow-ready
- quick-launch recipe flow
- guardrail and budget policy workflows
- approval and collaboration controls
- eval job lifecycle and threshold checks
- promotion readiness and promotion records

### Still maturing (implemented but requires sustained operational evidence)
- KPI outcomes and adoption/success deltas over longer windows
- governance policy tuning per organization
- drift and recommender calibration from larger production traffic

## Multi-User Scenarios (What Users Can Actually Do)

### Scenario A: Researcher (fast launch with guardrails)
1. Create dataset version and review readiness score.
2. Use environment recommendation and validate chosen profile.
3. Use quick launch with goal and budget tier.
4. Inspect run events and diagnosis if failure occurs.
5. Clone run with small config overrides for iteration.

Primary APIs:
- `/datasets/*`, `/environments/recommend`, `/environments/versions/*/validate`, `/runs/quick-launch`, `/runs/{id}/events`, `/runs/{id}/diagnose`, `/runs/{id}/clone`

### Scenario B: ML Platform Engineer (reliable execution)
1. Define templates with required keys and allowed trainers.
2. Validate run contract before launch.
3. Run precheck and guardrail checks.
4. Monitor metrics snapshots and lineage artifacts.

Primary APIs:
- `/templates/*`, `/runs/precheck`, `/runs/dry-run-validation`, `/runs/guardrail-check`, `/metrics/*`, `/lineage/{id}`

### Scenario C: Approver / Governance Reviewer
1. Set approval gate for critical runs.
2. Approve or reject using role-aware endpoints.
3. Add annotation and review decision log.
4. Check promotion readiness and decide promotion.

Primary APIs:
- `/runs/{id}/approval-gate`, `/runs/{id}/approval-decision`, `/runs/{id}/approve`, `/runs/{id}/reject`, `/runs/{id}/annotations`, `/runs/{id}/decision-log`, `/runs/{id}/promotion-readiness`, `/runs/{id}/promote`

### Scenario D: Reliability/Eval Operator
1. Create eval job for successful run.
2. Update eval job results and check threshold pass/fail.
3. Feed outcome into promotion readiness and reporting.

Primary APIs:
- `/eval-jobs`, `/eval-jobs/{id}`, `/eval-jobs/{id}/check-thresholds`, `/runs/{id}/promotion-readiness`

### Scenario E: Team Lead / Org Admin (collaboration + policy)
1. Create workspaces with member roles.
2. Set org budget policy and enforcement mode.
3. Review cost estimates and warnings/blocks.

Primary APIs:
- `/workspaces/*`, `/runs/budget-policy`, `/runs/estimate`, `/runs/guardrail-check`

## Git History Summary (Current Era)

Based on recent history (`git log` in this workspace), major delivered arcs include:

- Track A foundation and one-click/guardrail workflows (`7b310b8` and follow-ups)
- Environment recommendation and drift analysis (`66c7ef9`, `d33c432`)
- Track D schema hardening and business usability models/routes (`0eab747`, `1c324b6`)
- Eval and metrics infrastructure hardening (`79f5048`, `980ff7b`, `4689b1e`, `238376f`)
- Worker contract alignment and template key enforcement (`329d316`, `a90d9fc`)
- Repository hygiene cleanup (stray submodule gitlink removed: `7757d79`)

## Known Constraints and Risks

- Several quality goals in roadmaps are still marked "not yet measured" and need longer operational windows.
- Some behaviors are policy/threshold sensitive and may need tenant-specific calibration.
- Deprecation warnings remain in test output (Pydantic config style and `datetime.utcnow()` usage paths).

## Recommended Next Documentation Additions

1. Add a small "operator cookbook" table mapping each user role to exact API call sequence templates.
2. Add KPI trend appendix with weekly snapshots and target thresholds for each roadmap metric.
3. Add incident playbook references from diagnosis categories to recommended remediation scripts.

## Source References

Core code:
- `apps/api/trainrail_api/main.py`
- `apps/api/trainrail_api/routers/*.py`
- `apps/api/trainrail_api/services/*.py`
- `apps/worker/trainrail_worker/*`

Validation and test evidence:
- `tests/test_*.py`
- `artifacts/demo_runs/full_demo_20260314T143502Z_platformfull/report.json`

Roadmaps and prior docs:
- `docs/phase2-roadmap.md`
- `docs/phase3-roadmap.md`
- `docs/architecture.md`
- `docs/runbook.md`
