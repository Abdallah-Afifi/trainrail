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
        print(f"[kpi] HTTP error: {exc.code}", file=sys.stderr)
        return 1
    except urllib.error.URLError as exc:
        print(f"[kpi] Connection error: {exc}", file=sys.stderr)
        return 1

    kpis = payload.get("kpis", {})
    environment_metrics = payload.get("environment_metrics", {})
    template_metrics = payload.get("template_metrics", {})
    print("=== Trainrail Weekly KPI Snapshot ===")
    print(f"Window days: {payload.get('window_days')}")
    print(f"Total runs: {payload.get('total_runs')}")
    print(f"Run success rate: {kpis.get('run_success_rate')}")
    print(f"Retry rate: {kpis.get('retry_rate')}")
    print(f"Mean time to diagnosis (ms): {kpis.get('mean_time_to_diagnosis_ms')}")
    print(
        "Validated env profile adoption rate: "
        f"{kpis.get('validated_environment_profile_adoption_rate')}"
    )
    print(
        "Runs with validated env profile: "
        f"{environment_metrics.get('runs_with_validated_environment_profile')}"
    )
    print(
        "Failed environment validations: "
        f"{environment_metrics.get('failed_environment_validations')}"
    )
    print("Runs by template type:")
    for template_type, count in template_metrics.get("runs_by_template_type", {}).items():
        print(f"- {template_type}: {count}")
    print("Top failure categories:")
    for item in kpis.get("top_failure_categories", []):
        print(f"- {item.get('category')}: {item.get('count')}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
