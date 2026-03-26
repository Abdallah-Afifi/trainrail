# One-Click Deploy (Pilot)

## Goal

Bring up Trainrail locally for pilot demos in under 30 minutes.

## 1. Prepare environment

```bash
cp .env.example .env
```

Optionally edit `.env` values for ports and API key.

## 2. Start stack

```bash
docker compose -f infra/docker-compose.yml --env-file .env up --build -d
```

This starts:
- API (`TRAINRAIL_API_PORT`, default `8000`)
- Worker
- Redis

## 3. Verify health

```bash
curl http://127.0.0.1:${TRAINRAIL_API_PORT:-8000}/health
```

## 4. Run the demo script

```bash
TRAINRAIL_API_URL=http://127.0.0.1:${TRAINRAIL_API_PORT:-8000} \
TRAINRAIL_API_KEY=${TRAINRAIL_API_KEY:-trainrail-local-dev-key} \
./scripts/demo_e2e.sh
```

## 5. Tear down

```bash
docker compose -f infra/docker-compose.yml --env-file .env down
```

## Troubleshooting

- If protected endpoints return `401`, verify `TRAINRAIL_API_KEY` in `.env` matches request header.
- If runs stay queued, verify worker container is healthy and Redis is reachable.
- If startup fails on port binding, change `TRAINRAIL_API_PORT`/`TRAINRAIL_REDIS_PORT` in `.env`.
