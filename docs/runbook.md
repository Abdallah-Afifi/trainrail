# Trainrail Operational Runbook

## Purpose

This runbook documents how to start Trainrail locally and run an end-to-end demo flow for pilot onboarding.

For fastest setup path, use the deploy quickstart in `docs/deploy.md`.

## Prerequisites

- Docker and Docker Compose
- Python 3.11+ (optional for local non-container runs)

## Start Local Stack

From repository root:

```bash
docker compose -f infra/docker-compose.yml up --build
```

Services:
- API: `http://127.0.0.1:8000`
- Redis: `localhost:6379`
- Worker: consumes queued runs and updates status/events/artifacts

## Run E2E Demo Script

In a second terminal:

```bash
cd /path/to/trainrail
chmod +x scripts/demo_e2e.sh
./scripts/demo_e2e.sh
```

The script performs:
1. Preflight request.
2. Dataset and dataset-version creation.
3. Environment profile creation and validation.
4. Run creation linked to dataset and environment profile versions.
5. Polling run status until terminal state.
6. Fetching run events timeline.
7. Fetching lineage and artifacts.

## Bootstrap Research Session

Use a single command to start API + worker + redis and register a validated environment profile:

```bash
cd /path/to/trainrail
chmod +x scripts/bootstrap_research_session.sh
./scripts/bootstrap_research_session.sh
```

The bootstrap script performs:
1. Starts docker compose stack (`api`, `worker`, `redis`).
2. Creates an environment profile and immutable version.
3. Runs compatibility validation checks (CUDA/Python/framework/toolchain).
4. Prints `TRAINRAIL_ENV_PROFILE_VERSION_ID` for run creation payloads.

## Useful Commands

Health check:

```bash
curl http://127.0.0.1:8000/health
```

Get run status:

```bash
curl -H "X-API-Key: trainrail-local-dev-key" http://127.0.0.1:8000/runs/<run_id>
```

Get run events:

```bash
curl -H "X-API-Key: trainrail-local-dev-key" http://127.0.0.1:8000/runs/<run_id>/events
```

Get lineage:

```bash
curl -H "X-API-Key: trainrail-local-dev-key" http://127.0.0.1:8000/lineage/<run_id>
```

Get aggregated metrics:

```bash
curl -H "X-API-Key: trainrail-local-dev-key" http://127.0.0.1:8000/metrics
```

`/metrics` now includes `template_metrics` for reliability/failures by template type.

Validate an environment profile version:

```bash
curl -X POST \
	-H "X-API-Key: trainrail-local-dev-key" \
	-H "Content-Type: application/json" \
	-d '{"runtime_cuda_version":"12.1","runtime_python_version":"3.11.8","installed_packages":{"torch":"2.2.2"}}' \
	http://127.0.0.1:8000/environments/versions/<env_version_id>/validate
```

Get environment validation history:

```bash
curl -H "X-API-Key: trainrail-local-dev-key" \
	http://127.0.0.1:8000/environments/versions/<env_version_id>/validations
```

Get compact validation summary:

```bash
curl -H "X-API-Key: trainrail-local-dev-key" \
	http://127.0.0.1:8000/environments/versions/<env_version_id>/validation-summary
```

Create a training template:

```bash
curl -X POST \
	-H "X-API-Key: trainrail-local-dev-key" \
	-H "Content-Type: application/json" \
	-d '{"name":"sft-default-v1","template_type":"sft","required_config_keys":["epochs"],"allowed_trainers":["qlora-sft"]}' \
	http://127.0.0.1:8000/templates
```

Validate a run contract against a template:

```bash
curl -X POST \
	-H "X-API-Key: trainrail-local-dev-key" \
	-H "Content-Type: application/json" \
	-d '{"trainer":"qlora-sft","config":{"epochs":1}}' \
	http://127.0.0.1:8000/templates/<template_id>/validate-run-contract
```

Executor backend options in run config:
1. `synthetic` (default): lightweight simulation backend.
2. `container`: requires `container_image` in run config.

Filter validation history (only pass records, limited):

```bash
curl -H "X-API-Key: trainrail-local-dev-key" \
	"http://127.0.0.1:8000/environments/versions/<env_version_id>/validations?result=pass&limit=5"
```

Sort validation history oldest-first:

```bash
curl -H "X-API-Key: trainrail-local-dev-key" \
	"http://127.0.0.1:8000/environments/versions/<env_version_id>/validations?sort=asc"
```

Paginate and filter by time window:

```bash
curl -H "X-API-Key: trainrail-local-dev-key" \
	"http://127.0.0.1:8000/environments/versions/<env_version_id>/validations?offset=5&limit=5&since=2026-03-01T00:00:00Z"
```

The response includes `items`, `total`, `offset`, `limit`, and `next_offset` for pagination.

Get weekly KPI snapshot:

```bash
python3 scripts/weekly_kpi_snapshot.py
```

Get environment adoption report:

```bash
python3 scripts/environment_adoption_report.py
```

Get environment validation summary:

```bash
python3 scripts/environment_validation_summary.py --version-id <env_version_id>
```

## Troubleshooting

- If protected endpoints return `401 Unauthorized`, verify `X-API-Key` matches `TRAINRAIL_API_KEY`.
- If run status remains `queued`, verify worker container is running.
- If API cannot enqueue runs, verify Redis is reachable and `TRAINRAIL_REDIS_URL` is configured.
