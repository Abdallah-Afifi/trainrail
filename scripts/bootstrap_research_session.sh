#!/usr/bin/env bash
set -euo pipefail

API_URL="${TRAINRAIL_API_URL:-http://127.0.0.1:8000}"
API_KEY="${TRAINRAIL_API_KEY:-trainrail-local-dev-key}"
PROFILE_NAME="${TRAINRAIL_ENV_PROFILE_NAME:-pytorch-research}"
PROFILE_DESC="${TRAINRAIL_ENV_PROFILE_DESCRIPTION:-Default research environment profile}"
PROFILE_VERSION_LABEL="${TRAINRAIL_ENV_PROFILE_VERSION:-v1.0.0}"
FRAMEWORK="${TRAINRAIL_ENV_FRAMEWORK:-pytorch-2.2}"
CUDA_VERSION="${TRAINRAIL_ENV_CUDA_VERSION:-12.1}"
PYTHON_VERSION="${TRAINRAIL_ENV_PYTHON_VERSION:-3.11}"

request() {
  local method="$1"
  local path="$2"
  local data="${3:-}"

  if [[ -n "$data" ]]; then
    curl -sS -X "$method" "${API_URL}${path}" \
      -H "Content-Type: application/json" \
      -H "X-API-Key: ${API_KEY}" \
      -d "$data"
  else
    curl -sS -X "$method" "${API_URL}${path}" \
      -H "X-API-Key: ${API_KEY}"
  fi
}

echo "[bootstrap] Starting API/worker/redis stack"
docker compose -f infra/docker-compose.yml up -d --build

echo "[bootstrap] Waiting for API health"
health_ready=0
for _ in $(seq 1 30); do
  if curl -sS "${API_URL}/health" >/dev/null 2>&1; then
    health_ready=1
    break
  fi
  sleep 1
done

if [[ "$health_ready" -ne 1 ]]; then
  echo "[bootstrap] API did not become healthy in time" >&2
  exit 1
fi

echo "[bootstrap] Creating environment profile"
PROFILE_RESPONSE="$(request POST "/environments/profiles" "{\"name\":\"${PROFILE_NAME}\",\"description\":\"${PROFILE_DESC}\"}")"
PROFILE_ID="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["environment_profile_id"])' <<<"$PROFILE_RESPONSE")"

echo "[bootstrap] Creating environment profile version"
VERSION_RESPONSE="$(request POST "/environments/profiles/${PROFILE_ID}/versions" "{\"version_label\":\"${PROFILE_VERSION_LABEL}\",\"framework\":\"${FRAMEWORK}\",\"cuda_version\":\"${CUDA_VERSION}\",\"python_version\":\"${PYTHON_VERSION}\",\"toolchain\":{\"transformers\":\"4.40\",\"accelerate\":\"0.29\"}}")"
VERSION_ID="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["environment_profile_version_id"])' <<<"$VERSION_RESPONSE")"

echo "[bootstrap] Validating profile against local runtime hints"
VALIDATION_RESPONSE="$(request POST "/environments/versions/${VERSION_ID}/validate" "{\"runtime_cuda_version\":\"${CUDA_VERSION}\",\"runtime_python_version\":\"${PYTHON_VERSION}\",\"installed_packages\":{\"torch\":\"2.2.2\",\"transformers\":\"4.40.2\",\"accelerate\":\"0.29.1\"}}")"

echo "[bootstrap] Environment profile version ready: ${VERSION_ID}"
echo "[bootstrap] Validation summary:"
python3 -c 'import json,sys; p=json.load(sys.stdin); print("result={} score={}".format(p["result"], p["score"]))' <<<"$VALIDATION_RESPONSE"

echo "[bootstrap] Export this for run creation:"
echo "export TRAINRAIL_ENV_PROFILE_VERSION_ID=${VERSION_ID}"
