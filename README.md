# Trainrail

Trainrail is the reliability layer for LLM post-training.

It helps ML teams run fine-tuning jobs with fewer failures via:

- Preflight checks before runs
- Resilient run orchestration
- Failure triage and suggested remediations
- Reproducible lineage metadata

## v0 Scope

Trainrail v0 focuses on LoRA/QLoRA SFT workflows and includes:

- `POST /preflight`
- `POST /datasets`
- `POST /datasets/{dataset_id}/versions`
- `POST /datasets/versions/{version_id}/quality-report`
- `POST /environments/profiles`
- `POST /environments/profiles/{profile_id}/versions`
- `POST /environments/versions/{version_id}/validate`
- `GET /environments/versions/{version_id}/validations`
- `GET /environments/versions/{version_id}/validation-summary`
- `GET /environments/presets` (Feature 4: Environment Abstraction)
- `POST /environments/recommend` (Feature 4: Environment Abstraction)
- `GET /environments/profiles/{profile_id}/drift-analysis` (Feature 4: Environment Abstraction)
- `POST /templates`
- `GET /templates`
- `GET /templates/{template_id}`
- `POST /templates/{template_id}/validate-run-contract`

Validation history endpoint supports query parameters:

- `result=pass|fail`
- `sort=asc|desc` (default `desc`)
- `limit=1..200`
- `offset=0..n`
- `since=<ISO8601 timestamp>`
- `until=<ISO8601 timestamp>`

Validation history response shape:

- `items`: filtered validation records
- `total`: count before pagination slicing
- `offset`: current offset
- `limit`: requested limit
- `next_offset`: offset for next page or `null`
- `POST /runs`
- `GET /runs/{run_id}`
- `GET /runs/{run_id}/events`
- `GET /lineage/{run_id}`
- `GET /metrics`
  - supports `?days=7` for weekly windowed KPIs
  - includes `template_metrics` breakdown by template type and failure class

Failure classifier v2:

- Expanded realistic signatures (NCCL/OOM/CUDA/tokenizer/dataset)
- Confidence score in failure metadata
- Source snippet in failure metadata and run status response fields

## Feature 4: Environment Abstraction Layer

Provides hardware-agnostic environment recommendations and drift detection:

**Environment Presets** (`GET /environments/presets`):

- Curated hardware tiers (DEVELOPMENT, TESTING, PRODUCTION)
- Framework and CUDA version specifications
- Compatible templates and executors
- RAM/VRAM requirements and recommendations

**Environment Recommendations** (`POST /environments/recommend`):

- Input: model family, recipe type, trainingstrategy, dataset size
- Returns: ranked preset recommendations with VRAM calculations
- Supports model families: llama-2-7b/13b/70b, mistral-7b, code-llama-7b
- Training strategies: QLoRA (6GB for 7B), LoRA (10GB for 7B), full_finetune (16GB for 7B)
- Recipe multipliers: SFT (1x), DPO (2x), preference_optimization (2.5x)

**Profile Drift Analysis** (`GET /environments/profiles/{profile_id}/drift-analysis`):

- 7-day rolling window success rate analysis
- Detects sudden performance degradation (15%+ drop threshold)
- Provides likely cause diagnosis (PyTorch version, CUDA compatibility, OOM patterns)
- Generates remediation steps

## Monorepo Layout

- `apps/api`: FastAPI control plane
- `apps/worker`: async execution worker scaffold
- `docs`: architecture and delivery plan
- `infra`: deployment placeholders
- `tests`: test suite

## Quick Start

1. Create a virtual environment and install dependencies.
2. Run API server:

```bash
uvicorn trainrail_api.main:app --reload --app-dir apps/api
```

3. Health check:

```bash
curl http://127.0.0.1:8000/health
```

4. Protected endpoints require API key header.

Default local key:

```bash
export TRAINRAIL_API_KEY=trainrail-local-dev-key
```

Example authenticated request:

```bash
curl -X POST http://127.0.0.1:8000/runs \
	-H "Content-Type: application/json" \
	-H "X-API-Key: ${TRAINRAIL_API_KEY}" \
	-d '{"model_name":"meta-llama/Llama-3-8B","dataset_version_id":"dsv_example123","compute_target":"aws-us-east-1","trainer":"qlora-sft","config":{"max_attempts":2},"environment_profile_version_id":"epv_example123"}'
```

Runs require a validated environment profile version. Validate first via `POST /environments/versions/{version_id}/validate`.

Executor backend selection:

- Set `config.executor_backend` to `synthetic` (default) or `container`.
- `container` backend requires `config.container_image`.

5. Optional queue-backed local development:

```bash
docker compose -f infra/docker-compose.yml up --build
```

This boots `api + worker + redis` and enables queue-based run dispatch.

6. Run an end-to-end demo flow:

```bash
chmod +x scripts/demo_e2e.sh
./scripts/demo_e2e.sh
```

7. Bootstrap a research session with API + worker + validated environment profile:

```bash
chmod +x scripts/bootstrap_research_session.sh
./scripts/bootstrap_research_session.sh
```

See operational guide: `docs/runbook.md`.

Preflight probe tuning:

- `TRAINRAIL_MIN_DISK_GB` (default `20`)
- `TRAINRAIL_ARTIFACT_ENDPOINT` (default `https://example.com`)

Ops hardening:

- Structured request logging with correlation IDs (`X-Request-ID`)
- Basic per-key rate limiting on protected endpoints (`TRAINRAIL_RATE_LIMIT_PER_MIN`)
- 5xx exception logging with request IDs

Pilot packaging:

- Environment template: `.env.example`
- One-click deploy guide: `docs/deploy.md`
- One-command research bootstrap: `scripts/bootstrap_research_session.sh`
- Phase 2 roadmap: `docs/phase2-roadmap.md`

Weekly KPI tracking:

```bash
python3 scripts/weekly_kpi_snapshot.py
```

Environment adoption tracking:

```bash
python3 scripts/environment_adoption_report.py
```

Environment validation summary:

```bash
python3 scripts/environment_validation_summary.py --version-id epv_example123
```

Optional envs:

- `TRAINRAIL_KPI_WINDOW_DAYS` (default `7`)
- `TRAINRAIL_API_URL`
- `TRAINRAIL_API_KEY`
- `TRAINRAIL_ENV_ADOPTION_TARGET` (default `0.8`)
- `TRAINRAIL_ENV_PROFILE_VERSION_ID` (used by validation summary script)

## Status

This repository is a v0 starter scaffold with concrete architecture and implementation plan.

## Commit Discipline

- Make focused commits per completed unit of work.
- Use conventional-style messages: `feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`.
- Keep each commit scoped to one objective.
