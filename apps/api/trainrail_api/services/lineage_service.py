import json
from hashlib import sha256

from sqlmodel import Session, select

from trainrail_api.models.run import Run
from trainrail_api.services.artifact_service import list_artifacts_for_run


def get_lineage(session: Session, run_id: str) -> dict | None:
    run = session.exec(select(Run).where(Run.id == run_id)).first()
    if not run:
        return None

    config = json.loads(run.config_json)
    dataset_hash = sha256(run.dataset_uri.encode("utf-8")).hexdigest()[:16]
    config_hash = sha256(json.dumps(config, sort_keys=True).encode("utf-8")).hexdigest()[:16]
    code_hash = "unknown"  # Placeholder for git commit or source digest.
    artifacts = list_artifacts_for_run(session, run_id)

    return {
        "run_id": run_id,
        "dataset_hash": dataset_hash,
        "config_hash": config_hash,
        "code_hash": code_hash,
        "artifacts": [
            {
                "id": artifact.id,
                "kind": artifact.kind,
                "uri": artifact.uri,
                "metadata_json": artifact.metadata_json,
                "created_at": artifact.created_at.isoformat(),
            }
            for artifact in artifacts
        ],
    }
