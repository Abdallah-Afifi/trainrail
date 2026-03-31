import pytest

from trainrail_api.models.run import Run
from trainrail_worker.state_machine import transition_run


def test_valid_transition() -> None:
    run = Run(
        id="run_test1",
        model_name="model",
        dataset_uri="s3://dataset",
        compute_target="aws",
        trainer="qlora-sft",
        config_json="{}",
        status="queued",
    )
    transition_run(run, "provisioning")
    assert run.status == "provisioning"


def test_invalid_transition_raises() -> None:
    run = Run(
        id="run_test2",
        model_name="model",
        dataset_uri="s3://dataset",
        compute_target="aws",
        trainer="qlora-sft",
        config_json="{}",
        status="queued",
    )
    with pytest.raises(ValueError):
        transition_run(run, "succeeded")


def test_retry_transition_running_to_queued() -> None:
    run = Run(
        id="run_test3",
        model_name="model",
        dataset_uri="s3://dataset",
        compute_target="aws",
        trainer="qlora-sft",
        config_json="{}",
        status="running",
    )
    transition_run(run, "queued")
    assert run.status == "queued"


def test_evaluation_transition_path() -> None:
    run = Run(
        id="run_test4",
        model_name="model",
        dataset_uri="s3://dataset",
        compute_target="aws",
        trainer="qlora-sft",
        config_json="{}",
        status="running",
    )
    transition_run(run, "evaluating")
    assert run.status == "evaluating"
    transition_run(run, "succeeded")
    assert run.status == "succeeded"
