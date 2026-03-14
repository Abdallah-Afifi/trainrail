from sqlalchemy import text
from sqlmodel import Session, delete

from trainrail_api.db import engine, init_db
from trainrail_api.models.artifact import Artifact
from trainrail_api.models.eval_job import EvalJob, EvalResult
from trainrail_api.models.run import Run
from trainrail_api.services.lineage_service import get_lineage


def _reset_data() -> None:
    with Session(engine) as session:
        session.exec(text("UPDATE run SET eval_job_id = NULL"))
        session.exec(delete(EvalResult))
        session.exec(delete(EvalJob))
        session.exec(delete(Artifact))
        session.exec(delete(Run))
        session.commit()


def test_lineage_includes_persisted_artifacts() -> None:
    init_db()
    _reset_data()

    with Session(engine) as session:
        run = Run(
            id="run_lineage",
            model_name="model",
            dataset_uri="s3://dataset",
            compute_target="aws",
            trainer="qlora-sft",
            config_json="{}",
            status="succeeded",
        )
        session.add(run)
        session.add(
            Artifact(
                run_id="run_lineage",
                kind="model",
                uri="s3://trainrail-artifacts/run_lineage/model-final",
                metadata_json='{"format": "safetensors"}',
            )
        )
        session.commit()

    with Session(engine) as session:
        lineage = get_lineage(session, "run_lineage")

    assert lineage is not None
    assert len(lineage["artifacts"]) == 1
    assert lineage["artifacts"][0]["kind"] == "model"
    assert isinstance(lineage["reproducibility_score"], int)
    assert 0 <= lineage["reproducibility_score"] <= 100
    assert isinstance(lineage["missing_reproducibility_components"], list)
