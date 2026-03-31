#!/usr/bin/env bash
set -euo pipefail

API_URL="${TRAINRAIL_API_URL:-http://127.0.0.1:8000}"
API_KEY="${TRAINRAIL_API_KEY:-trainrail-local-dev-key}"
MAX_ATTEMPTS="${TRAINRAIL_DEMO_MAX_ATTEMPTS:-25}"
SLEEP_SECONDS="${TRAINRAIL_DEMO_SLEEP_SECONDS:-1}"

print_json() {
  if command -v jq >/dev/null 2>&1; then
    jq .
  else
    cat
  fi
}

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

echo "[demo] Running preflight"
request POST "/preflight" '{"instance_type":"g5.2xlarge","image":"nvidia/cuda:12.1.0-runtime-ubuntu22.04","framework":"pytorch-2.2","script_path":"train.py"}' | print_json

echo "[demo] Listing available environment presets"
request GET "/environments/presets" | print_json

echo "[demo] Getting environment recommendation for Llama-2-7B QLoRA training"
request POST "/environments/recommend" '{"model_family":"llama-2-7b","recipe_type":"sft","dataset_size":10000,"training_strategy":"qlora","preferred_executor":"container"}' | print_json

echo "[demo] Creating dataset"
DATASET_RESPONSE="$(request POST "/datasets" '{"name":"demo-support-dataset","description":"Demo dataset for Trainrail"}')"
DATASET_ID="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["dataset_id"])' <<<"$DATASET_RESPONSE")"

echo "[demo] Creating dataset version"
VERSION_RESPONSE="$(request POST "/datasets/${DATASET_ID}/versions" '{"source_uri":"s3://datasets/alpaca-v1","schema_definition":{"columns":["instruction","output"]},"row_count":1000}')"
DATASET_VERSION_ID="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["dataset_version_id"])' <<<"$VERSION_RESPONSE")"

echo "[demo] Creating environment profile"
ENV_PROFILE_RESPONSE="$(request POST "/environments/profiles" '{"name":"demo-pytorch-research","description":"Demo environment profile"}')"
ENV_PROFILE_ID="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["environment_profile_id"])' <<<"$ENV_PROFILE_RESPONSE")"

echo "[demo] Creating environment profile version"
ENV_VERSION_RESPONSE="$(request POST "/environments/profiles/${ENV_PROFILE_ID}/versions" '{"version_label":"v1.0.0","framework":"pytorch-2.2","cuda_version":"12.1","python_version":"3.11","toolchain":{"transformers":"4.40","accelerate":"0.29"}}')"
ENV_VERSION_ID="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["environment_profile_version_id"])' <<<"$ENV_VERSION_RESPONSE")"

echo "[demo] Validating environment profile version"
request POST "/environments/versions/${ENV_VERSION_ID}/validate" '{"runtime_cuda_version":"12.1.1","runtime_python_version":"3.11.9","installed_packages":{"torch":"2.2.2","transformers":"4.40.2","accelerate":"0.29.1"}}' | print_json

echo "[demo] Creating run"
RUN_RESPONSE="$(request POST "/runs" '{"model_name":"meta-llama/Llama-3-8B","dataset_version_id":"'"${DATASET_VERSION_ID}"'","compute_target":"aws-us-east-1","trainer":"qlora-sft","config":{"epochs":1},"environment_profile_version_id":"'"${ENV_VERSION_ID}"'"}')"
RUN_ID="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["run_id"])' <<<"$RUN_RESPONSE")"

echo "[demo] Run created: ${RUN_ID}"

attempt=1
while [[ "$attempt" -le "$MAX_ATTEMPTS" ]]; do
  STATUS_JSON="$(request GET "/runs/${RUN_ID}")"
  STATUS="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["status"])' <<<"$STATUS_JSON")"
  echo "[demo] Attempt ${attempt}/${MAX_ATTEMPTS}: status=${STATUS}"

  if [[ "$STATUS" == "succeeded" || "$STATUS" == "failed" ]]; then
    break
  fi

  sleep "$SLEEP_SECONDS"
  attempt=$((attempt + 1))
done

echo "[demo] Final status"
request GET "/runs/${RUN_ID}" | print_json

echo "[demo] Analyzing environment profile drift (quality degradation)"
request GET "/environments/profiles/${ENV_PROFILE_ID}/drift-analysis" | print_json

echo "[demo] Run events"
request GET "/runs/${RUN_ID}/events" | print_json

echo "[demo] Lineage and artifacts"
request GET "/lineage/${RUN_ID}" | print_json

echo "[demo] Complete"
