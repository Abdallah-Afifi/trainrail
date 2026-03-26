from trainrail_api.schemas.preflight import CheckResult
from trainrail_api.services.preflight_scoring import score_preflight


def test_preflight_score_pass_case() -> None:
    checks = [
        CheckResult(name="gpu_detected", passed=True, detail="ok"),
        CheckResult(name="cuda_compat", passed=True, detail="ok"),
    ]
    result, score, remediation = score_preflight(checks)
    assert result == "pass"
    assert score == 100
    assert remediation == ["No action needed"]


def test_preflight_score_fail_case() -> None:
    checks = [
        CheckResult(name="gpu_detected", passed=False, detail="missing"),
        CheckResult(name="cuda_compat", passed=True, detail="ok"),
    ]
    result, score, remediation = score_preflight(checks)
    assert result == "fail"
    assert score == 50
    assert len(remediation) >= 1
