import json
from hashlib import sha256

from sqlmodel import Session, select

from trainrail_api.models.dataset_version import DatasetVersion
from trainrail_api.models.environment_profile_version import EnvironmentProfileVersion
from trainrail_api.models.run import Run
from trainrail_api.models.run_dataset_link import RunDatasetLink
from trainrail_api.models.run_environment_link import RunEnvironmentLink
from trainrail_api.models.run_template_link import RunTemplateLink
from trainrail_api.models.training_template import TrainingTemplate
from trainrail_api.services.artifact_service import list_artifacts_for_run


def get_lineage(session: Session, run_id: str) -> dict | None:
    run = session.exec(select(Run).where(Run.id == run_id)).first()
    if not run:
        return None

    config = json.loads(run.config_json)
    dataset_hash = sha256(run.dataset_uri.encode("utf-8")).hexdigest()[:16]
    config_hash = sha256(json.dumps(config, sort_keys=True).encode("utf-8")).hexdigest()[:16]
    code_hash = "unknown"  # Placeholder for git commit or source digest.
    link = session.exec(select(RunDatasetLink).where(RunDatasetLink.run_id == run_id)).first()
    env_link = session.exec(select(RunEnvironmentLink).where(RunEnvironmentLink.run_id == run_id)).first()
    template_link = session.exec(select(RunTemplateLink).where(RunTemplateLink.run_id == run_id)).first()
    dataset_version = None
    environment_profile_version = None
    training_template = None
    if link:
        dataset_version = session.exec(
            select(DatasetVersion).where(DatasetVersion.id == link.dataset_version_id)
        ).first()
    if env_link:
        environment_profile_version = session.exec(
            select(EnvironmentProfileVersion).where(
                EnvironmentProfileVersion.id == env_link.environment_profile_version_id
            )
        ).first()
    if template_link:
        training_template = session.exec(
            select(TrainingTemplate).where(TrainingTemplate.id == template_link.training_template_id)
        ).first()
    artifacts = list_artifacts_for_run(session, run_id)

    reproducibility = calculate_reproducibility_score(
        dataset_version_id=link.dataset_version_id if link else None,
        dataset_content_hash=dataset_version.content_hash if dataset_version else None,
        environment_profile_version_id=(
            env_link.environment_profile_version_id if env_link else None
        ),
        environment_profile_hash=(
            environment_profile_version.content_hash if environment_profile_version else None
        ),
        training_template_id=template_link.training_template_id if template_link else None,
        training_template_type=training_template.template_type if training_template else None,
        artifact_count=len(artifacts),
    )

    return {
        "run_id": run_id,
        "dataset_version_id": link.dataset_version_id if link else None,
        "dataset_content_hash": dataset_version.content_hash if dataset_version else None,
        "environment_profile_version_id": (
            env_link.environment_profile_version_id if env_link else None
        ),
        "environment_profile_hash": (
            environment_profile_version.content_hash if environment_profile_version else None
        ),
        "training_template_id": template_link.training_template_id if template_link else None,
        "training_template_type": training_template.template_type if training_template else None,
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
        "reproducibility_score": reproducibility["score"],
        "missing_reproducibility_components": reproducibility["missing_components"],
    }


def calculate_reproducibility_score(
    *,
    dataset_version_id: str | None,
    dataset_content_hash: str | None,
    environment_profile_version_id: str | None,
    environment_profile_hash: str | None,
    training_template_id: str | None,
    training_template_type: str | None,
    artifact_count: int,
) -> dict:
    score = 0
    missing_components: list[str] = []

    if dataset_version_id:
        score += 15
    else:
        missing_components.append("dataset_version_id")

    if dataset_content_hash:
        score += 20
    else:
        missing_components.append("dataset_content_hash")

    if environment_profile_version_id:
        score += 15
    else:
        missing_components.append("environment_profile_version_id")

    if environment_profile_hash:
        score += 20
    else:
        missing_components.append("environment_profile_hash")

    if training_template_id:
        score += 10
    else:
        missing_components.append("training_template_id")

    if training_template_type:
        score += 10
    else:
        missing_components.append("training_template_type")

    if artifact_count > 0:
        score += 10
    else:
        missing_components.append("artifacts")

    return {"score": score, "missing_components": missing_components}
