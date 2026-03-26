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
3. Run creation linked to dataset version.
4. Polling run status until terminal state.
5. Fetching run events timeline.
6. Fetching lineage and artifacts.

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

Get weekly KPI snapshot:

```bash
python3 scripts/weekly_kpi_snapshot.py
```

## Troubleshooting

- If protected endpoints return `401 Unauthorized`, verify `X-API-Key` matches `TRAINRAIL_API_KEY`.
- If run status remains `queued`, verify worker container is running.
- If API cannot enqueue runs, verify Redis is reachable and `TRAINRAIL_REDIS_URL` is configured.
