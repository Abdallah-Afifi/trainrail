#!/usr/bin/env python3
import json
import os
import sys
import urllib.error
import urllib.request


def main() -> int:
    base_url = os.getenv("TRAINRAIL_API_URL", "http://127.0.0.1:8000")
    api_key = os.getenv("TRAINRAIL_API_KEY", "trainrail-local-dev-key")
    days = os.getenv("TRAINRAIL_KPI_WINDOW_DAYS", "7")

    url = f"{base_url}/metrics?days={days}"
    req = urllib.request.Request(url, headers={"X-API-Key": api_key})

    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        print(f"[env-report] HTTP error: {exc.code}", file=sys.stderr)
        return 1
    except urllib.error.URLError as exc:
        print(f"[env-report] Connection error: {exc}", file=sys.stderr)
        return 1

    kpis = payload.get("kpis", {})
    environment_metrics = payload.get("environment_metrics", {})

    print("=== Trainrail Environment Adoption Report ===")
    print(f"Window days: {payload.get('window_days')}")
    print(f"Total runs: {payload.get('total_runs')}")
    print(
        "Validated environment adoption rate: "
        f"{kpis.get('validated_environment_profile_adoption_rate')}"
    )
    print(f"Runs with environment profile: {environment_metrics.get('runs_with_environment_profile')}")
    print(
        "Runs with validated environment profile: "
        f"{environment_metrics.get('runs_with_validated_environment_profile')}"
    )
    print(
        "Failed environment validations: "
        f"{environment_metrics.get('failed_environment_validations')}"
    )

    target_rate = os.getenv("TRAINRAIL_ENV_ADOPTION_TARGET", "0.8")
    try:
        target_value = float(target_rate)
    except ValueError:
        target_value = 0.8

    actual_rate = kpis.get("validated_environment_profile_adoption_rate")
    meets_target = isinstance(actual_rate, (int, float)) and actual_rate >= target_value
    print(f"Target adoption rate: {target_value}")
    print(f"Target met: {meets_target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
