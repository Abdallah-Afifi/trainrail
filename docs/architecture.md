# Trainrail v0 Architecture

## Product Wedge

Trainrail provides reliability for LLM post-training runs.

v0 user promise: launch a fine-tuning run with confidence, detect failures quickly, and recover consistently.

## High-Level Components

1. API Control Plane (FastAPI)
- Accepts preflight and run requests.
- Persists run metadata.
- Exposes run status, logs summary, and lineage.

2. Worker Plane
- Pulls queued jobs.
- Executes preflight routines and training launch routines.
- Updates state transitions and emits structured events.

3. Metadata Store (initially SQLite)
- Stores runs, checks, artifacts, and lineage.
- Can be swapped for Postgres in production.

4. Object Store (v0 abstraction)
- Stores checkpoints and artifacts.
- v0 uses URI references only; implementation can point to S3/GCS/MinIO.

## Core Flows

### 1) Preflight Flow
1. Client submits environment + training context.
2. API validates payload and creates preflight job.
3. Worker performs checks:
- GPU presence and health
- CUDA/driver compatibility markers
- Disk capacity and throughput sanity
- Basic network and container readiness
4. Result returns pass/fail + actionable remediation hints.

### 2) Run Launch Flow
1. Client posts run config (model, dataset URI, trainer config, compute target).
2. API creates run in `queued` state.
3. Worker transitions run:
- `queued -> provisioning -> running -> succeeded|failed`
4. Worker records checkpoints and structured errors.
5. API serves status and timeline.

### 3) Failure Triage Flow
1. Worker captures stderr/stdout snippets and exit metadata.
2. Error classifier maps known signatures (OOM, NCCL, CUDA mismatch, dataset issues).
3. API returns category + suggested fix.

### 4) Lineage Flow
For each run, persist:
- dataset hash or version
- config hash
- code hash/commit
- artifact URIs

## Data Model (v0)

- `runs`
  - id, status, model_name, dataset_uri, config_json, failure_category, created_at, updated_at
- `preflight_reports`
  - id, run_id (nullable), result, checks_json, created_at
- `artifacts`
  - id, run_id, kind, uri, metadata_json
- `lineage`
  - id, run_id, dataset_hash, config_hash, code_hash

## Non-Goals (v0)

- Full distributed training scheduler
- Data labeling UI
- Full experiment tracking replacement
- Multi-tenant RBAC and billing

## Scalability Path

- Replace in-memory queue with Redis/RQ or Celery.
- Replace SQLite with Postgres.
- Add Kubernetes job executor.
- Add event bus for webhooks and notifications.
