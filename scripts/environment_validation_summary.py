#!/usr/bin/env python3
import argparse
import json
import os
import sys
import urllib.error
import urllib.request


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Fetch and print environment validation summary for a profile version."
    )
    parser.add_argument(
        "--version-id",
        default=os.getenv("TRAINRAIL_ENV_PROFILE_VERSION_ID"),
        help="Environment profile version id (defaults to TRAINRAIL_ENV_PROFILE_VERSION_ID).",
    )
    parser.add_argument(
        "--api-url",
        default=os.getenv("TRAINRAIL_API_URL", "http://127.0.0.1:8000"),
        help="Trainrail API base URL.",
    )
    parser.add_argument(
        "--api-key",
        default=os.getenv("TRAINRAIL_API_KEY", "trainrail-local-dev-key"),
        help="Trainrail API key.",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    if not args.version_id:
        print(
            "[env-summary] Missing version id. Pass --version-id or set TRAINRAIL_ENV_PROFILE_VERSION_ID.",
            file=sys.stderr,
        )
        return 1

    url = f"{args.api_url}/environments/versions/{args.version_id}/validation-summary"
    req = urllib.request.Request(url, headers={"X-API-Key": args.api_key})

    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        print(f"[env-summary] HTTP error: {exc.code}", file=sys.stderr)
        return 1
    except urllib.error.URLError as exc:
        print(f"[env-summary] Connection error: {exc}", file=sys.stderr)
        return 1

    print("=== Trainrail Environment Validation Summary ===")
    print(f"Environment profile version: {payload.get('environment_profile_version_id')}")
    print(f"Total validations: {payload.get('total_validations')}")
    print(f"Pass count: {payload.get('pass_count')}")
    print(f"Fail count: {payload.get('fail_count')}")
    print(f"Latest result: {payload.get('latest_result')}")
    print(f"Latest validated at: {payload.get('latest_validated_at')}")
    print(f"Average score: {payload.get('average_score')}")
    print(f"Median score: {payload.get('median_score')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
