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
- `POST /runs`
- `GET /runs/{run_id}`
- `GET /lineage/{run_id}`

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

4. Optional queue-backed local development:

```bash
docker compose -f infra/docker-compose.yml up --build
```

This boots `api + worker + redis` and enables queue-based run dispatch.

## Status

This repository is a v0 starter scaffold with concrete architecture and implementation plan.

## Commit Discipline

- Make focused commits per completed unit of work.
- Use conventional-style messages: `feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`.
- Keep each commit scoped to one objective.
