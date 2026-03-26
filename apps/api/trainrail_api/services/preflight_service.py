from trainrail_api.schemas.preflight import CheckResult, PreflightRequest, PreflightResponse
from trainrail_api.services.preflight_probes import collect_preflight_checks
from trainrail_api.services.preflight_scoring import score_preflight


def run_preflight(request: PreflightRequest) -> PreflightResponse:
    checks: list[CheckResult] = collect_preflight_checks(request)

    result, score, remediation = score_preflight(checks)

    return PreflightResponse(
        result=result,
        score=score,
        checks=checks,
        remediation=remediation,
    )
