from trainrail_api.schemas.preflight import CheckResult, PreflightRequest, PreflightResponse


def run_preflight(_request: PreflightRequest) -> PreflightResponse:
    # v0 stub checks; replace with real host/container probes.
    checks = [
        CheckResult(name="gpu_detected", passed=True, detail="GPU visible in runtime"),
        CheckResult(name="cuda_compat", passed=True, detail="Driver/CUDA markers look compatible"),
        CheckResult(name="disk_space", passed=True, detail="Sufficient disk for checkpoints"),
        CheckResult(name="network", passed=True, detail="Artifact endpoint reachable"),
    ]

    return PreflightResponse(
        result="pass",
        checks=checks,
        remediation=["No action needed"],
    )
