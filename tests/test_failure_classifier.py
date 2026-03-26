from trainrail_api.services.failure_classifier import classify_failure


def test_classify_known_nccl_error() -> None:
    result = classify_failure(["NCCL WARN connection timed out"])
    assert result["category"] == "nccl_error"
    assert result["confidence"] >= 0.9
    assert "NCCL" in result["remediation"]
    assert "NCCL" in result["source_snippet"]


def test_classify_unknown_error() -> None:
    result = classify_failure(["totally unrelated failure"])
    assert result["category"] == "unknown_failure"
    assert result["confidence"] <= 0.25
    assert result["remediation"]
    assert result["source_snippet"]
