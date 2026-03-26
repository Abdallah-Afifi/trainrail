from hashlib import sha256

from trainrail_api.services.runs_service import RUNS


def get_lineage(run_id: str) -> dict | None:
    run = RUNS.get(run_id)
    if not run:
        return None

    payload = run["payload"]
    dataset_hash = sha256(payload["dataset_uri"].encode("utf-8")).hexdigest()[:16]
    config_hash = sha256(str(payload.get("config", {})).encode("utf-8")).hexdigest()[:16]
    code_hash = "unknown"  # Placeholder for git commit or source digest.

    return {
        "run_id": run_id,
        "dataset_hash": dataset_hash,
        "config_hash": config_hash,
        "code_hash": code_hash,
        "artifacts": [],
    }
