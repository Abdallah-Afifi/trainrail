from trainrail_api.schemas.preflight import CheckResult


def score_preflight(checks: list[CheckResult]) -> tuple[str, int, list[str]]:
    total = len(checks)
    passed = sum(1 for check in checks if check.passed)
    score = int((passed / total) * 100) if total > 0 else 0

    if passed == total:
        return "pass", score, ["No action needed"]

    remediation: list[str] = []
    for check in checks:
        if check.passed:
            continue
        if check.name == "gpu_detected":
            remediation.append("Ensure at least one healthy GPU is attached to the instance")
        elif check.name == "cuda_compat":
            remediation.append("Align CUDA toolkit, driver, and framework versions")
        elif check.name == "disk_space":
            remediation.append("Increase disk volume or reduce checkpoint frequency")
        elif check.name == "network":
            remediation.append("Validate network egress and artifact endpoint reachability")
        else:
            remediation.append(f"Fix failed preflight check: {check.name}")

    return "fail", score, remediation
