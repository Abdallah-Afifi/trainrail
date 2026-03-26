from trainrail_api.schemas.preflight import CheckResult, PreflightRequest, PreflightResponse
from trainrail_api.services.preflight_scoring import score_preflight


def run_preflight(_request: PreflightRequest) -> PreflightResponse:
    # v0 stub checks; replace with real host/container probes.
    checks = [
        CheckResult(name="gpu_detected", passed=True, detail="GPU visible in runtime"),
        CheckResult(name="cuda_compat", passed=True, detail="Driver/CUDA markers look compatible"),
        CheckResult(name="disk_space", passed=True, detail="Sufficient disk for checkpoints"),
        CheckResult(name="network", passed=True, detail="Artifact endpoint reachable"),
    ]

    result, score, remediation = score_preflight(checks)

    return PreflightResponse(
        result=result,
        score=score,
        checks=checks,
        remediation=remediation,
    )
