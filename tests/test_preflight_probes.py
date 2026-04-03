from trainrail_api.schemas.preflight import PreflightRequest
from trainrail_api.services.preflight_probes import probe_disk_space, probe_network


def test_probe_disk_space_reports_check(monkeypatch) -> None:
    monkeypatch.setenv("TRAINRAIL_MIN_DISK_GB", "1")
    check = probe_disk_space()
    assert check.name == "disk_space"
    assert isinstance(check.passed, bool)
    assert check.detail


def test_probe_network_invalid_endpoint(monkeypatch) -> None:
    monkeypatch.setenv("TRAINRAIL_ARTIFACT_ENDPOINT", "not-a-url")
    check = probe_network()
    assert check.name == "network"
    assert check.passed is False


def test_preflight_request_shape() -> None:
    payload = PreflightRequest(
        instance_type="g5.2xlarge",
        image="nvidia/cuda:12.1.0-runtime-ubuntu22.04",
        framework="pytorch-2.2",
        script_path="train.py",
    )
    assert payload.instance_type
    assert payload.image
    assert payload.framework
    assert payload.script_path
