from trainrail_api.services.failure_classifier import classify_failure


def test_classify_known_nccl_error() -> None:
    category, remediation = classify_failure(["NCCL WARN connection timed out"])
    assert category == "nccl_error"
    assert "NCCL" in remediation


def test_classify_unknown_error() -> None:
    category, remediation = classify_failure(["totally unrelated failure"])
    assert category == "unknown_failure"
    assert remediation
