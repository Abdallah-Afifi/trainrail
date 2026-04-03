import json

from sqlmodel import Session, select

from trainrail_api.models.artifact import Artifact


def record_artifact(
    session: Session,
    run_id: str,
    kind: str,
    uri: str,
    metadata: dict | None = None,
) -> Artifact:
    artifact = Artifact(
        run_id=run_id,
        kind=kind,
        uri=uri,
        metadata_json=json.dumps(metadata or {}, sort_keys=True),
    )
    session.add(artifact)
    session.commit()
    session.refresh(artifact)
    return artifact


def list_artifacts_for_run(session: Session, run_id: str) -> list[Artifact]:
    return list(
        session.exec(
            select(Artifact).where(Artifact.run_id == run_id).order_by(Artifact.created_at)
        )
    )


def get_latest_artifact_by_kind(
    session: Session,
    run_id: str,
    kind: str,
) -> Artifact | None:
    return session.exec(
        select(Artifact)
        .where(Artifact.run_id == run_id)
        .where(Artifact.kind == kind)
        .order_by(Artifact.created_at.desc())
    ).first()
