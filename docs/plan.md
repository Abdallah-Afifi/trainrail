# Trainrail Execution Plan

## Progress Snapshot

- Milestone A: completed
- Milestone B: completed
- Milestone C: completed
- Milestone D: completed

## Phase 0 - Validation (Week 1)

- Conduct 10 customer interviews with ML engineers.
- Validate top pains: preflight reliability, crash recovery, failure triage.
- Confirm willingness to pay for reliability gains.

Exit criteria:
- 3 design partners agree to pilot.

## Phase 1 - v0 Build (Weeks 2-5)

### Milestone A: API and Schema
- Define endpoints for preflight, run creation, status, and lineage.
- Add payload validation and consistent error envelopes.

### Milestone B: Worker and State Machine
- Implement run state transitions.
- Add basic executor stub and job polling loop.

### Milestone C: Preflight and Triage
- Implement base checks and result scoring.
- Implement first-pass error classifier with remediation mapping.

### Milestone D: Lineage and Artifacts
- Persist deterministic hashes and artifact references.
- Provide lineage endpoint.

Exit criteria:
- One end-to-end run with synthetic workload.

## Phase 2 - Pilot (Weeks 6-8)

- Onboard 2-3 design partners.
- Gather reliability metrics:
  - failed starts reduced
  - time to diagnose reduced
  - successful run throughput improved
- Convert pilots into paid engagements.

Phase 2 expansion plan (post-pilot): `docs/phase2-roadmap.md`

## Phase 1.5 - Production Readiness (Next)

- Queue backend with Redis for run dispatch.
- Local `api + worker + redis` orchestration via Docker compose.
- API key auth for protected endpoints.
- Run timeline events endpoint (`/runs/{run_id}/events`).
- Operational runbook for demo and pilot onboarding.

### Immediate Next Priorities

- Add retry semantics for failed runs and track retry attempts. (completed)
- Add simple aggregated metrics endpoint for run outcomes and failure categories. (completed)
- Replace stub preflight checks with real host probes. (completed)
- Execute customer pilot demos with `scripts/demo_e2e.sh` and capture feedback.
- Generate weekly KPI snapshot from `/metrics?days=7` and event logs. (completed)

### Recently Completed Enhancements

- Failure classifier v2 with realistic signatures, confidence, and source snippets.
- Structured logging, correlation IDs, rate limiting, and improved 5xx observability.
- One-click deploy documentation and environment template for pilot onboarding.
- Phase 2 Milestone 1 core: dataset registry, versioning, quality reports, and run linkage to dataset versions.

## KPIs

- Preflight catch rate
- Mean time to recovery (MTTR) for failed runs
- Run success rate
- Time-to-first-successful-run

## Risks and Mitigations

- Risk: Too broad scope.
  - Mitigation: Stay narrow on LoRA/QLoRA SFT only.
- Risk: Environment-specific failures are noisy.
  - Mitigation: Start with signature-based triage and expand incrementally.
- Risk: Slow sales cycle.
  - Mitigation: Use paid pilot with white-glove onboarding.
