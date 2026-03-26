# Trainrail Phase 2 Roadmap

## Goal

Expand from post-training reliability wedge into the broader "Make LLMs Easy to Train" vision while preserving fast iteration and pilot velocity.

## Current Status

- Milestone 1 complete.
- Milestone 2 in progress.
- Milestone 2 delivered so far:
	- Environment profile schema/versioning API.
	- Compatibility validation endpoint and stored validation records.
	- Run launch policy requiring validated environment profiles.
	- Lineage + run timeline exposing environment profile identifiers.
	- KPI/environment adoption reporting (`metrics`, weekly snapshot, dedicated script).
	- Validation history API with filters/pagination/sort and compact summary endpoint/script.
- Milestone 3 started:
	- Training template schema + API and validated run-contract endpoint.
	- Optional run linkage to templates with timeline/lineage identifiers.
	- Worker template adapters for `sft` and `dpo` execution semantics.
	- Pluggable executor interface with `synthetic` and `container` backend adapters.
	- Metrics expanded by template type and failure class (`template_metrics`).

## Milestone 1: DatasetOps Foundation (Weeks 1-4)

### Problem

Teams cannot reliably manage evolving training datasets, schema drift, and reproducibility at scale.

### Scope

- Dataset registry with immutable dataset versions.
- Dataset ingestion manifest (source URI, schema, row count, hash).
- Dataset quality checks (null rates, schema mismatch, duplicate sample signals).
- API links from runs to explicit dataset versions.

### Build Order

1. Add `datasets` and `dataset_versions` models and endpoints.
2. Add ingestion pipeline metadata writer and version hashing.
3. Add quality check report schema and storage.
4. Integrate run creation to require dataset version IDs.

### Success Metrics

- `>= 95%` of new runs reference explicit dataset version IDs.
- Dataset reproducibility audits pass on `>= 90%` sampled runs.
- Time to diagnose dataset-related failures reduced by `>= 40%`.

### Exit Criteria

- Pilot teams can create, inspect, and pin dataset versions per run.
- Dataset version lineage appears in run and weekly KPI reporting.

## Milestone 2: Research Environment Layer (Weeks 5-8)

### Problem

ML researchers lose time recreating environments and troubleshooting notebook/runtime drift.

### Scope

- Reproducible experiment environment templates (framework/CUDA/python/toolchain).
- Environment preflight bundle (SDK, CUDA, package compatibility checks).
- One-command session bootstrap for API + worker + environment profile.
- Experiment profile attached to run events and lineage.

### Build Order

1. Define environment profile schema and versioning.
2. Build profile validator and compatibility checker endpoint.
3. Add bootstrap command docs and runbook workflow.
4. Attach environment profile IDs to run metadata/events.

### Success Metrics

- Environment setup time for pilots under `30 minutes`.
- Environment mismatch incidents reduced by `>= 50%`.
- `>= 80%` of runs launched with a validated environment profile.

### Exit Criteria

- Pilot teams can pick a profile and launch without manual environment debugging.
- Run timeline and reports include environment profile identifiers.

## Milestone 3: Training Abstraction Expansion (Weeks 9-12)

### Problem

Current run abstraction is useful for SFT/QLoRA but not enough for broader specialization workflows.

### Scope

- Add job templates for SFT, DPO, and preference optimization workflows.
- Introduce pluggable executor interface (local, container, cluster connectors).
- Add richer failure classifier signatures from real pilot logs.
- Add per-template KPIs and success/failure benchmarking.

### Build Order

1. Define template schema and validated job contract.
2. Implement SFT + DPO template adapters.
3. Add executor abstraction with one additional backend adapter.
4. Extend metrics dashboards by template type and failure class.

### Success Metrics

- At least `3` training templates used by pilots in production-like tests.
- Run success rate improves `>= 20%` across supported templates.
- Mean time to diagnosis reduced `>= 30%` versus baseline pilots.

### Exit Criteria

- Users can launch multiple specialization workflows via one stable API shape.
- Metrics clearly compare reliability by template and environment profile.

## Dependency Notes

- Milestone 1 is prerequisite for dataset-aware training templates.
- Milestone 2 is prerequisite for reliable multi-template rollout.
- Milestone 3 consumes telemetry from Milestones 1 and 2.

## Operating Rhythm

- Weekly KPI snapshot generated via `scripts/weekly_kpi_snapshot.py`.
- Weekly pilot review with top 3 blockers and top 3 wins.
- Every milestone ends with one demo recording and one design-partner debrief.

## Out of Scope for Phase 2

- Full pretraining cluster scheduler replacement.
- Fully managed data lake/warehouse product.
- Marketplace ecosystem and billing automation.

## Phase Compliance Matrix (Measured 2026-03-26)

This section distinguishes implementation completeness from success-metric attainment.

### Milestone 1 (DatasetOps)

| Item | Status | Evidence |
| --- | --- | --- |
| Build order scope implemented | Complete | Dataset/version APIs, run linkage, lineage and quality metadata are live and exercised in demo flows. |
| `>= 95%` runs reference dataset version IDs | In progress | Current runs are dataset-linked in demo/pilot samples; formal rolling window reporting not yet separated as a dedicated threshold check. |
| Reproducibility audits `>= 90%` sampled runs | In progress | Lineage hashes and dataset/environment/template artifacts are present; audit sampling policy needs formal cadence sign-off. |
| Diagnose dataset failure time `>= 40%` reduction | Not yet measured | Failure/event artifacts exist; baseline and elapsed-time comparison dataset has not been formally captured. |

### Milestone 2 (Research Environment Layer)

| Item | Status | Evidence |
| --- | --- | --- |
| Build order scope implemented | Complete | Environment profile/versioning, validation records/history/summary, launch policy enforcement, and metadata attachment are implemented and tested. |
| Setup time under 30 minutes | In progress | Bootstrap and demo workflows are scripted; stopwatch-based pilot timing report still needed for formal acceptance. |
| Mismatch incidents reduced `>= 50%` | Not yet measured | Validator and enforcement are in place; incident-rate delta requires baseline + observation window. |
| `>= 80%` runs with validated environment profile | Not yet meeting target | Current adoption snapshot is `0.75` (`scripts/environment_adoption_report.py`, 2026-03-26). |

### Milestone 3 (Training Abstraction Expansion)

| Item | Status | Evidence |
| --- | --- | --- |
| Build order scope implemented | Complete | Template schema/contract API, SFT+DPO adapters, pluggable executors (`synthetic`, `container`), and template metrics are live. |
| `>= 3` templates used by pilots | In progress | Core template framework is active; additional distinct production-like template usage must be recorded in pilot windows. |
| Success rate improves `>= 20%` | Not yet measured | Current 7-day snapshot shows template reliability breakdown but no baseline comparison window committed. |
| MTTD reduced `>= 30%` | Not yet measured | Failure classification/event timeline are present; formal before/after diagnosis timing study pending. |

### Latest KPI Snapshot (2026-03-26 Post-Fix)

- Source: `scripts/weekly_kpi_snapshot.py`
- Window: 7 days
- Total runs: 5 (4 with environment profiles)
- Run success rate: 0.60
- Validated environment adoption: **1.0** (4 validated / 4 with environment profiles) — denominator aligned to use only runs with environment profiles
- Template run counts: `untemplated=2`, `dpo=3`
- Top observed failure class: `executor_backend_unsupported`

### Acceptance Closeout Checklist

1. ✓ Fix KPI denominator alignment between weekly snapshot and adoption report — denominator now uses `runs_with_environment_profile` base.
2. Record two-week baseline and post-change windows for success rate and diagnosis time.
3. Add a pilot evidence table (team, template, env profile version, outcome) to support milestone sign-off.
4. Mark each metric row above as `Met`/`Not met` with links to saved report artifacts.
