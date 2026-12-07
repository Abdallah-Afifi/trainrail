# Trainrail

A reliability layer for LLM fine-tuning runs. Trainrail checks a machine before a run starts, runs the job through a queue with retries, explains why it failed when it does, and records what went into it.

It targets LoRA/QLoRA supervised fine-tuning. It is a v0 platform, not a training framework: it wraps the trainer you already use.

## What it does

- **Preflight checks.** Probes the host for GPU, CUDA, free disk and network reachability, and scores the result before any compute is spent.
- **Run orchestration.** Runs move through a state machine (`queued -> provisioning -> running -> succeeded | failed`). A worker pulls them from a Redis queue and retries up to `max_attempts`, recording each attempt as a timeline event.
- **Failure triage.** A classifier matches log output against known signatures (NCCL, out-of-memory, CUDA mismatch, tokenizer, dataset) and returns a category, a confidence score, the matching snippet and a suggested fix.
- **Lineage.** Each run records its dataset version, config, environment profile and artifacts, so a result can be traced and reproduced.
- **Environment profiles.** Versioned, validated environment definitions; a run cannot launch on an unvalidated profile.
- **Datasets and templates.** Versioned datasets with quality reports, and training templates (SFT, DPO) with run-contract validation.
- **Metrics.** Run, retry and failure-class KPIs, overall or over a time window.
- **Hardening.** API-key auth, per-key rate limiting, request IDs in structured logs, and sandboxed validation of uploaded files.

## Architecture

```
client ──HTTP──▶ API (FastAPI) ──▶ SQLite (SQLModel)
                     │
                     └──enqueue──▶ Redis ──▶ worker ──▶ executor (synthetic | container)
```

- `apps/api` — the FastAPI control plane: routers, services, models.
- `apps/worker` — the worker: queue polling, the run state machine, retries, executors.
- `infra/docker-compose.yml` — API, worker and Redis together.

More detail in [docs/architecture.md](docs/architecture.md).

## Quick start

Requires Python 3.11+.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export TRAINRAIL_API_KEY=trainrail-local-dev-key
uvicorn trainrail_api.main:app --reload --app-dir apps/api
curl http://127.0.0.1:8000/health
```

With the worker and Redis:

```bash
docker compose -f infra/docker-compose.yml up --build
./scripts/demo_e2e.sh   # end-to-end demo run
```

`trainrail-local-dev-key` is a local development default. Set your own key outside local use.

## Tests

```bash
PYTHONPATH=apps/api:apps/worker pytest -q
```

CI runs the same suite on every push.

## Documentation

- [docs/reference.md](docs/reference.md) — every endpoint, configuration variable and script
- [docs/runbook.md](docs/runbook.md) — operating the API and worker
- [docs/deploy.md](docs/deploy.md) — deployment
- [docs/uploads.md](docs/uploads.md) — the file upload API
- [docs/phase2-roadmap.md](docs/phase2-roadmap.md), [docs/phase3-roadmap.md](docs/phase3-roadmap.md) — roadmap

## Authors

Abdallah Afifi and Adham Mohamed.
