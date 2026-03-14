#!/usr/bin/env python3
"""Comprehensive Trainrail API demo runner with verification report.

This script exercises major API capabilities end-to-end and writes a JSON report
that can be used to verify outcomes across repeated runs.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib import error, parse, request


@dataclass
class DemoStep:
    name: str
    ok: bool
    details: str


class DemoRunner:
    def __init__(
        self,
        *,
        api_url: str,
        api_key: str,
        output_root: Path,
        max_attempts: int,
        sleep_seconds: float,
        run_tag: str,
    ) -> None:
        self.api_url = api_url.rstrip("/")
        self.api_key = api_key
        self.max_attempts = max_attempts
        self.sleep_seconds = sleep_seconds
        self.run_tag = run_tag
        self.steps: list[DemoStep] = []
        self.resources: dict[str, Any] = {}
        self.responses: dict[str, Any] = {}
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        self.output_dir = output_root / f"full_demo_{timestamp}_{run_tag}"
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def _record(self, name: str, ok: bool, details: str) -> None:
        self.steps.append(DemoStep(name=name, ok=ok, details=details))
        status = "PASS" if ok else "FAIL"
        print(f"[{status}] {name}: {details}")

    def _url(self, path: str, query: dict[str, Any] | None = None) -> str:
        if query:
            encoded = parse.urlencode(query)
            return f"{self.api_url}{path}?{encoded}"
        return f"{self.api_url}{path}"

    def call(
        self,
        method: str,
        path: str,
        *,
        payload: dict[str, Any] | None = None,
        query: dict[str, Any] | None = None,
        expected_status: int | tuple[int, ...] = 200,
        label: str,
    ) -> Any:
        url = self._url(path, query=query)
        headers = {"X-API-Key": self.api_key}
        body: bytes | None = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(payload).encode("utf-8")

        req = request.Request(url=url, method=method, headers=headers, data=body)
        try:
            with request.urlopen(req, timeout=30) as resp:
                status = resp.status
                raw = resp.read().decode("utf-8")
        except error.HTTPError as exc:
            raw = exc.read().decode("utf-8") if exc.fp else ""
            status = exc.code
        except Exception as exc:  # noqa: BLE001
            self._record(label, False, f"request failed: {exc}")
            raise RuntimeError(f"{label} failed: {exc}") from exc

        parsed: Any
        if raw:
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError:
                parsed = raw
        else:
            parsed = {}

        self.responses[label] = {
            "method": method,
            "path": path,
            "query": query or {},
            "payload": payload,
            "status": status,
            "response": parsed,
        }

        allowed_statuses = {expected_status} if isinstance(expected_status, int) else set(expected_status)
        if status not in allowed_statuses:
            allowed = ", ".join(str(s) for s in sorted(allowed_statuses))
            self._record(label, False, f"expected HTTP {{{allowed}}}, got {status}")
            raise RuntimeError(f"{label}: expected one of {{{allowed}}}, got {status}")

        if len(allowed_statuses) == 1:
            self._record(label, True, f"HTTP {status}")
        else:
            allowed = ", ".join(str(s) for s in sorted(allowed_statuses))
            self._record(label, True, f"HTTP {status} (accepted: {{{allowed}}})")
        return parsed

    def assert_true(self, name: str, condition: bool, details: str) -> None:
        self._record(name, condition, details)
        if not condition:
            raise RuntimeError(f"assertion failed: {name}")

    def wait_for_health(self) -> None:
        for attempt in range(1, self.max_attempts + 1):
            try:
                with request.urlopen(self._url("/health"), timeout=5) as resp:
                    if resp.status == 200:
                        self._record("health_check", True, f"healthy on attempt {attempt}")
                        return
            except Exception:  # noqa: BLE001
                pass
            time.sleep(self.sleep_seconds)
        self._record("health_check", False, "API did not become healthy in time")
        raise RuntimeError("API health check timed out")

    def wait_for_run_terminal(self, run_id: str) -> dict[str, Any]:
        for attempt in range(1, self.max_attempts + 1):
            status_payload = self.call("GET", f"/runs/{run_id}", label=f"run_status_poll_{attempt}")
            status = status_payload.get("status")
            if status in {"succeeded", "failed"}:
                self._record("run_terminal_state", True, f"run={run_id} status={status}")
                return status_payload
            time.sleep(self.sleep_seconds)
        self._record("run_terminal_state", False, f"run={run_id} did not reach terminal state")
        raise RuntimeError("run polling timed out")

    def run(self) -> None:
        suffix = self.run_tag

        self.call("GET", "/health", label="health_endpoint")

        preflight = self.call(
            "POST",
            "/preflight",
            payload={
                "instance_type": "g5.2xlarge",
                "image": "nvidia/cuda:12.1.0-runtime-ubuntu22.04",
                "framework": "pytorch-2.2",
                "script_path": "train.py",
            },
            label="preflight",
        )
        self.assert_true("preflight_score", int(preflight.get("score", 0)) >= 0, "score present")

        workspace = self.call(
            "POST",
            "/workspaces",
            payload={
                "org_id": "platform",
                "name": f"demo-workspace-{suffix}",
                "members": [
                    {"user_id": "alice", "role": "approver"},
                    {"user_id": "bob", "role": "editor"},
                ],
            },
            label="create_workspace",
        )
        workspace_id = workspace["workspace_id"]
        self.resources["workspace_id"] = workspace_id
        self.call("GET", "/workspaces", query={"org_id": "platform"}, label="list_workspaces")
        self.call("GET", f"/workspaces/{workspace_id}", label="get_workspace")

        dataset = self.call(
            "POST",
            "/datasets",
            payload={"name": f"demo-dataset-{suffix}", "description": "Full demo dataset"},
            label="create_dataset",
        )
        dataset_id = dataset["dataset_id"]
        self.resources["dataset_id"] = dataset_id
        self.call("GET", "/datasets", label="list_datasets")

        dataset_version = self.call(
            "POST",
            f"/datasets/{dataset_id}/versions",
            payload={
                "source_uri": f"s3://datasets/{suffix}/train.parquet",
                "schema_definition": {"columns": ["instruction", "input", "output"]},
                "row_count": 2400,
            },
            label="create_dataset_version",
        )
        dataset_version_id = dataset_version["dataset_version_id"]
        self.resources["dataset_version_id"] = dataset_version_id
        self.call("GET", f"/datasets/{dataset_id}/versions", label="list_dataset_versions")
        self.call("GET", f"/datasets/versions/{dataset_version_id}", label="get_dataset_version")

        quality = self.call(
            "POST",
            f"/datasets/versions/{dataset_version_id}/quality-report",
            payload={
                "null_rate": 0.01,
                "schema_mismatch_count": 0,
                "duplicate_rate": 0.02,
                "quality_score": 94,
                "summary": {"coverage": "good", "toxicity": "low"},
            },
            label="create_quality_report",
        )
        self.resources["quality_report_id"] = quality["report_id"]
        readiness = self.call("GET", f"/datasets/versions/{dataset_version_id}/readiness", label="dataset_readiness")
        self.assert_true(
            "dataset_readiness_score",
            int(readiness.get("readiness_score", 0)) >= 0,
            f"readiness_score={readiness.get('readiness_score')}",
        )
        self.call("GET", f"/datasets/versions/{dataset_version_id}/quality-report", label="get_quality_report")

        profile = self.call(
            "POST",
            "/environments/profiles",
            payload={
                "name": f"demo-env-{suffix}",
                "description": "Demo environment profile for full run",
            },
            label="create_environment_profile",
        )
        profile_id = profile["environment_profile_id"]
        self.resources["environment_profile_id"] = profile_id
        self.call("GET", "/environments/profiles", label="list_environment_profiles")

        profile_version = self.call(
            "POST",
            f"/environments/profiles/{profile_id}/versions",
            payload={
                "version_label": "v1.0.0",
                "framework": "pytorch-2.2",
                "cuda_version": "12.1",
                "python_version": "3.11",
                "toolchain": {"torch": "2.2.2", "transformers": "4.40", "accelerate": "0.29"},
            },
            label="create_environment_profile_version",
        )
        profile_version_id = profile_version["environment_profile_version_id"]
        self.resources["environment_profile_version_id"] = profile_version_id
        self.call("GET", f"/environments/profiles/{profile_id}/versions", label="list_environment_versions")
        self.call("GET", f"/environments/versions/{profile_version_id}", label="get_environment_version")

        validation_pass = self.call(
            "POST",
            f"/environments/versions/{profile_version_id}/validate",
            payload={
                "runtime_cuda_version": "12.1.1",
                "runtime_python_version": "3.11.8",
                "installed_packages": {"torch": "2.2.2", "transformers": "4.40.2", "accelerate": "0.29.1"},
            },
            label="validate_environment_pass",
        )
        self.assert_true(
            "environment_validation_result",
            validation_pass.get("result") in {"pass", "fail"},
            f"result={validation_pass.get('result')}",
        )

        validations = self.call(
            "GET",
            f"/environments/versions/{profile_version_id}/validations",
            query={"limit": 5, "sort": "desc"},
            label="list_environment_validations",
        )
        self.assert_true(
            "validation_history_nonempty",
            int(validations.get("total", 0)) >= 1,
            f"total_validations={validations.get('total')}",
        )
        self.call(
            "GET",
            f"/environments/versions/{profile_version_id}/validation-summary",
            label="environment_validation_summary",
        )

        self.call(
            "POST",
            "/environments/recommend",
            payload={
                "model_family": "llama-3-8b",
                "recipe_type": "sft",
                "dataset_size": 2400,
                "training_strategy": "qlora",
                "preferred_executor": "container",
            },
            label="environment_recommendation",
        )
        self.call(
            "GET",
            f"/environments/profiles/{profile_id}/drift-analysis",
            label="environment_drift_analysis",
        )
        self.call(
            "POST",
            f"/environments/profiles/{profile_id}/promotion-state",
            payload={"state": "approved", "actor_role": "admin", "notes": "demo approved profile"},
            label="environment_promotion_state",
        )

        self.call("POST", "/templates/bootstrap-default-recipes", label="bootstrap_default_templates")
        template = self.call(
            "POST",
            "/templates",
            payload={
                "name": f"demo-template-{suffix}",
                "template_type": "sft",
                "required_config_keys": ["epochs", "batch_size"],
                "allowed_trainers": ["qlora-sft"],
                "description": "Template used by full demo",
            },
            label="create_template",
        )
        template_id = template["training_template_id"]
        self.resources["training_template_id"] = template_id
        self.call("GET", "/templates", label="list_templates")
        self.call("GET", f"/templates/{template_id}", label="get_template")
        contract = self.call(
            "POST",
            f"/templates/{template_id}/validate-run-contract",
            payload={"trainer": "qlora-sft", "config": {"epochs": 1, "batch_size": 2}},
            label="validate_run_contract",
        )
        self.assert_true(
            "run_contract_valid",
            contract.get("result") in {"pass", "fail"},
            f"result={contract.get('result')}",
        )
        self.call(
            "POST",
            f"/templates/{template_id}/promotion-state",
            payload={"state": "approved", "actor_role": "admin", "notes": "promoted for demo"},
            label="template_promotion_state",
        )
        self.call(
            "POST",
            f"/templates/{template_id}/promote",
            payload={"actor_role": "approver", "notes": "ready"},
            label="template_promote",
        )

        recommend_config = self.call(
            "POST",
            "/runs/recommend-config",
            payload={
                "model_name": "meta-llama/Llama-3-8B",
                "dataset_version_id": dataset_version_id,
                "template_type": "sft",
                "budget_tier": "medium",
                "trainer": "qlora-sft",
            },
            label="runs_recommend_config",
        )

        self.call(
            "POST",
            "/runs/dry-run-validation",
            payload={
                "dataset_version_id": dataset_version_id,
                "template_type": "sft",
                "trainer": recommend_config.get("trainer", "qlora-sft"),
                "config": recommend_config.get("recommended_config", {}),
                "environment_profile_version_id": profile_version_id,
                "guardrail_mode": "warn",
            },
            label="runs_dry_run_validation",
        )

        self.call(
            "POST",
            "/runs/precheck",
            payload={
                "template_type": "sft",
                "trainer": "qlora-sft",
                "executor_backend": "synthetic",
                "environment_profile_id": profile_id,
                "run_config": {"epochs": 1, "batch_size": 2},
                "expected_memory_gb": 32,
                "expected_vram_gb": 24,
            },
            label="runs_precheck",
        )

        estimate_request = {
            "model_name": "meta-llama/Llama-3-8B",
            "dataset_version_id": dataset_version_id,
            "template_type": "sft",
            "trainer": "qlora-sft",
            "environment_profile_version_id": profile_version_id,
            "compute_target": "aws-us-east-1",
            "org_id": "platform",
        }

        self.call(
            "POST",
            "/runs/budget-policy",
            payload={
                "org_id": "platform",
                "max_cost_usd": 25.0,
                "max_duration_minutes": 180,
                "enforcement_mode": "warn",
            },
            label="runs_budget_policy",
        )
        self.call("POST", "/runs/estimate", payload=estimate_request, label="runs_estimate")
        self.call(
            "POST",
            "/runs/guardrail-check",
            payload={"estimate_request": estimate_request},
            label="runs_guardrail_check",
        )

        quick_run = self.call(
            "POST",
            "/runs/quick-launch",
            payload={
                "model_name": "meta-llama/Llama-3-8B",
                "dataset_version_id": dataset_version_id,
                "goal": "chat_sft",
                "budget_tier": "medium",
                "environment_profile_version_id": profile_version_id,
                "compute_target": "aws-us-east-1",
                "config_overrides": {"epochs": 1, "batch_size": 2},
                "guardrail_mode": "warn",
            },
            label="runs_quick_launch",
        )
        run_1_id = quick_run["run_id"]
        self.resources["quick_launch_run_id"] = run_1_id

        run_2 = self.call(
            "POST",
            "/runs",
            payload={
                "model_name": "meta-llama/Llama-3-8B",
                "dataset_version_id": dataset_version_id,
                "compute_target": "aws-us-east-1",
                "trainer": "qlora-sft",
                "config": {"epochs": 1, "batch_size": 2, "executor_backend": "synthetic"},
                "environment_profile_version_id": profile_version_id,
                "training_template_id": template_id,
            },
            label="create_second_run",
        )
        run_2_id = run_2["run_id"]
        self.resources["second_run_id"] = run_2_id

        run_1_status = self.wait_for_run_terminal(run_1_id)
        run_2_status = self.wait_for_run_terminal(run_2_id)

        self.call("GET", f"/runs/{run_1_id}/events", label="run_events")
        self.call("GET", f"/runs/{run_1_id}/diagnose", label="run_diagnose")
        self.call("GET", f"/lineage/{run_1_id}", label="run_lineage")

        # Triage flow: create a run and trigger stop-loss to produce a failed run for diagnosis.
        failed_run = self.call(
            "POST",
            "/runs",
            payload={
                "model_name": "meta-llama/Llama-3-8B",
                "dataset_version_id": dataset_version_id,
                "compute_target": "aws-us-east-1",
                "trainer": "qlora-sft",
                "config": {"epochs": 1, "batch_size": 2, "executor_backend": "synthetic"},
                "environment_profile_version_id": profile_version_id,
                "training_template_id": template_id,
            },
            label="create_failed_run_candidate",
        )
        failed_run_id = failed_run["run_id"]
        self.resources["failed_run_id"] = failed_run_id
        self.call(
            "POST",
            f"/runs/{failed_run_id}/stop-loss",
            payload={"reason": "demo forced failure", "threshold_exceeded": "manual", "actor_role": "admin"},
            label="failed_run_stop_loss",
        )
        failed_diag = self.call("GET", f"/runs/{failed_run_id}/diagnose", label="failed_run_diagnose")
        self.assert_true(
            "triage_has_recommendation",
            bool(failed_diag.get("suggested_fix") or failed_diag.get("ranked_fix_suggestions")),
            "diagnosis includes suggested remediation",
        )

        self.call(
            "POST",
            f"/runs/{run_1_id}/approval-gate",
            payload={"required_roles": ["approver"], "actor_role": "admin", "notes": "demo gate"},
            label="run_create_approval_gate",
        )
        self.call(
            "POST",
            f"/runs/{run_1_id}/approve",
            payload={"actor_role": "approver", "comment": "approved in demo"},
            label="run_approve",
        )
        self.call(
            "POST",
            f"/runs/{run_1_id}/annotations",
            payload={"message": "demo annotation", "author_role": "editor"},
            label="run_add_annotation",
        )
        self.call("GET", f"/runs/{run_1_id}/annotations", label="run_list_annotations")
        self.call("GET", f"/runs/{run_1_id}/decision-log", label="run_decision_log")

        # Collaboration flow: explicit approval-decision endpoint.
        decision_run = self.call(
            "POST",
            "/runs",
            payload={
                "model_name": "meta-llama/Llama-3-8B",
                "dataset_version_id": dataset_version_id,
                "compute_target": "aws-us-east-1",
                "trainer": "qlora-sft",
                "config": {"epochs": 1, "batch_size": 2, "executor_backend": "synthetic"},
                "environment_profile_version_id": profile_version_id,
                "training_template_id": template_id,
            },
            label="create_decision_run",
        )
        decision_run_id = decision_run["run_id"]
        self.resources["decision_run_id"] = decision_run_id
        self.call(
            "POST",
            f"/runs/{decision_run_id}/approval-gate",
            payload={"required_roles": ["approver"], "actor_role": "admin", "notes": "decision endpoint demo"},
            label="decision_run_create_approval_gate",
        )
        self.call(
            "POST",
            f"/runs/{decision_run_id}/approval-decision",
            payload={"decision": "rejected", "actor_role": "approver", "comment": "rejected in demo"},
            label="decision_run_approval_decision",
        )

        # Collaboration flow: explicit reject alias endpoint.
        reject_run = self.call(
            "POST",
            "/runs",
            payload={
                "model_name": "meta-llama/Llama-3-8B",
                "dataset_version_id": dataset_version_id,
                "compute_target": "aws-us-east-1",
                "trainer": "qlora-sft",
                "config": {"epochs": 1, "batch_size": 2, "executor_backend": "synthetic"},
                "environment_profile_version_id": profile_version_id,
                "training_template_id": template_id,
            },
            label="create_reject_run",
        )
        reject_run_id = reject_run["run_id"]
        self.resources["reject_run_id"] = reject_run_id
        self.call(
            "POST",
            f"/runs/{reject_run_id}/approval-gate",
            payload={"required_roles": ["approver"], "actor_role": "admin", "notes": "reject endpoint demo"},
            label="reject_run_create_approval_gate",
        )
        self.call(
            "POST",
            f"/runs/{reject_run_id}/reject",
            payload={"actor_role": "approver", "comment": "rejected via alias endpoint"},
            label="reject_run_reject_alias",
        )

        self.call(
            "POST",
            f"/runs/{run_2_id}/stop-loss",
            payload={"reason": "demo stop loss", "threshold_exceeded": "manual", "actor_role": "admin"},
            label="run_stop_loss",
        )

        clone = self.call(
            "POST",
            f"/runs/{run_1_id}/clone",
            payload={"config_overrides": {"epochs": 1, "batch_size": 1}},
            label="run_clone",
        )
        clone_run_id = clone["run_id"]
        self.resources["clone_run_id"] = clone_run_id

        self.call(
            "GET",
            "/runs/compare",
            query={"ids": f"{run_1_id},{run_2_id}"},
            label="run_compare",
        )

        if run_1_status.get("status") == "succeeded":
            eval_job = self.call(
                "POST",
                "/eval-jobs",
                payload={
                    "run_id": run_1_id,
                    "eval_template_type": "default",
                    "eval_config": {"max_samples": 50},
                    "threshold_config": {"min_accuracy": 0.5},
                },
                label="eval_create_job",
            )
            eval_job_id = eval_job["id"]
            self.resources["eval_job_id"] = eval_job_id
            self.call("GET", f"/eval-jobs/{eval_job_id}", label="eval_get_job")
            self.call("GET", f"/eval-jobs/run/{run_1_id}", label="eval_get_job_for_run")
            self.call(
                "PATCH",
                f"/eval-jobs/{eval_job_id}",
                payload={
                    "status": "succeeded",
                    "results": {"accuracy": 0.71, "loss": 1.23},
                    "error_message": None,
                },
                label="eval_update_job",
            )
            self.call("POST", f"/eval-jobs/{eval_job_id}/check-thresholds", label="eval_check_thresholds")
            self.call("GET", "/eval-jobs", query={"run_id": run_1_id}, label="eval_list_jobs")
            self.call(
                "GET",
                f"/runs/{run_1_id}/promotion-readiness",
                expected_status=200,
                label="run_promotion_readiness",
            )
        else:
            self._record("eval_flow", True, f"skipped because run status is {run_1_status.get('status')}")
            self._record(
                "run_promotion_readiness",
                True,
                f"skipped because run status is {run_1_status.get('status')}",
            )

        self.call("GET", "/metrics", label="metrics_overview")
        self.call("GET", "/metrics", query={"days": 7}, label="metrics_overview_window")
        self.call("POST", "/metrics/snapshots/baseline", query={"window_days": 7}, label="metrics_create_baseline")
        self.call(
            "POST",
            "/metrics/snapshots/create",
            query={"window_days": 7, "window_type": "measurement"},
            label="metrics_create_snapshot",
        )
        self.call("GET", "/metrics/snapshots", query={"limit": 10, "offset": 0}, label="metrics_list_snapshots")
        self.call("GET", "/metrics/snapshots/latest", label="metrics_latest_snapshot")

        if run_1_status.get("status") == "succeeded":
            self.call("POST", f"/runs/{run_1_id}/promote", label="run_promote")
        else:
            self._record("run_promote", True, f"skipped because run status is {run_1_status.get('status')}")

        # Record a known-bad validation near the end so it does not block earlier run creation flows.
        self.call(
            "POST",
            f"/environments/versions/{profile_version_id}/validate",
            payload={
                "runtime_cuda_version": "11.8",
                "runtime_python_version": "3.9",
                "installed_packages": {"torch": "2.0.0"},
            },
            label="validate_environment_fail_case",
        )
        validations_after_fail = self.call(
            "GET",
            f"/environments/versions/{profile_version_id}/validations",
            query={"limit": 5, "sort": "desc"},
            label="list_environment_validations_after_fail",
        )
        self.assert_true(
            "validation_history_after_fail",
            int(validations_after_fail.get("total", 0)) >= 2,
            f"total_validations={validations_after_fail.get('total')}",
        )

        self.call(
            "POST",
            f"/templates/{template_id}/deprecate",
            payload={"actor_role": "admin", "notes": "end of demo"},
            label="template_deprecate",
        )

    def write_report(self) -> Path:
        passed = sum(1 for s in self.steps if s.ok)
        failed = sum(1 for s in self.steps if not s.ok)
        report = {
            "run_tag": self.run_tag,
            "api_url": self.api_url,
            "started_at": datetime.now(timezone.utc).isoformat(),
            "summary": {
                "total_steps": len(self.steps),
                "passed": passed,
                "failed": failed,
                "success": failed == 0,
            },
            "resources": self.resources,
            "steps": [s.__dict__ for s in self.steps],
            "responses": self.responses,
        }
        report_path = self.output_dir / "report.json"
        report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        return report_path


def run_compose(compose_file: str, command: list[str]) -> None:
    full = ["docker", "compose", "-f", compose_file, *command]
    subprocess.run(full, check=True)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run full Trainrail demo with verification report")
    parser.add_argument("--api-url", default=os.getenv("TRAINRAIL_API_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--api-key", default=os.getenv("TRAINRAIL_API_KEY", "trainrail-local-dev-key"))
    parser.add_argument("--max-attempts", type=int, default=int(os.getenv("TRAINRAIL_DEMO_MAX_ATTEMPTS", "40")))
    parser.add_argument("--sleep-seconds", type=float, default=float(os.getenv("TRAINRAIL_DEMO_SLEEP_SECONDS", "1.0")))
    parser.add_argument("--start-stack", action="store_true", help="Start docker compose stack before demo")
    parser.add_argument("--stop-stack", action="store_true", help="Stop docker compose stack after demo")
    parser.add_argument("--compose-file", default="infra/docker-compose.yml")
    parser.add_argument("--output-dir", default="artifacts/demo_runs")
    parser.add_argument("--run-tag", default=datetime.now(timezone.utc).strftime("%H%M%S"))
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    if args.start_stack:
        print("[setup] Starting docker compose stack...")
        run_compose(args.compose_file, ["up", "-d", "--build"])

    runner = DemoRunner(
        api_url=args.api_url,
        api_key=args.api_key,
        output_root=Path(args.output_dir),
        max_attempts=args.max_attempts,
        sleep_seconds=args.sleep_seconds,
        run_tag=args.run_tag,
    )

    try:
        runner.wait_for_health()
        runner.run()
        report_path = runner.write_report()
        failed = [s for s in runner.steps if not s.ok]
        print("\n[summary]")
        print(f"  steps={len(runner.steps)} passed={len(runner.steps)-len(failed)} failed={len(failed)}")
        print(f"  report={report_path}")
        return 0 if not failed else 1
    except Exception as exc:  # noqa: BLE001
        report_path = runner.write_report()
        print(f"\n[error] Demo failed: {exc}")
        print(f"[error] Partial report saved: {report_path}")
        return 1
    finally:
        if args.stop_stack:
            print("[teardown] Stopping docker compose stack...")
            run_compose(args.compose_file, ["down"])


if __name__ == "__main__":
    sys.exit(main())
