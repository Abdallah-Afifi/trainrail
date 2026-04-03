import os
import shutil
import socket
import subprocess
from urllib.parse import urlparse

from trainrail_api.schemas.preflight import CheckResult, PreflightRequest


def collect_preflight_checks(request: PreflightRequest) -> list[CheckResult]:
    return [
        probe_gpu_detected(),
        probe_cuda_compat(request),
        probe_disk_space(),
        probe_network(),
    ]


def probe_gpu_detected() -> CheckResult:
    if not shutil.which("nvidia-smi"):
        return CheckResult(
            name="gpu_detected",
            passed=False,
            detail="nvidia-smi not found on PATH",
        )

    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (subprocess.SubprocessError, OSError) as exc:
        return CheckResult(name="gpu_detected", passed=False, detail=f"GPU probe failed: {exc}")

    names = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    if result.returncode == 0 and names:
        return CheckResult(
            name="gpu_detected",
            passed=True,
            detail=f"Detected {len(names)} GPU(s): {', '.join(names[:2])}",
        )

    detail = result.stderr.strip() or "No GPUs reported by nvidia-smi"
    return CheckResult(name="gpu_detected", passed=False, detail=detail)


def probe_cuda_compat(request: PreflightRequest) -> CheckResult:
    image_hint = request.image.lower()
    framework_hint = request.framework.lower()

    if "cuda" not in image_hint and "cuda" not in framework_hint:
        return CheckResult(
            name="cuda_compat",
            passed=False,
            detail="No CUDA marker found in image/framework metadata",
        )

    if not shutil.which("nvidia-smi"):
        return CheckResult(
            name="cuda_compat",
            passed=False,
            detail="Cannot verify CUDA compatibility without nvidia-smi",
        )

    try:
        result = subprocess.run(
            ["nvidia-smi"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (subprocess.SubprocessError, OSError) as exc:
        return CheckResult(name="cuda_compat", passed=False, detail=f"CUDA probe failed: {exc}")

    if result.returncode != 0:
        detail = result.stderr.strip() or "nvidia-smi returned non-zero status"
        return CheckResult(name="cuda_compat", passed=False, detail=detail)

    return CheckResult(
        name="cuda_compat",
        passed=True,
        detail="CUDA marker found and nvidia-smi is responsive",
    )


def probe_disk_space() -> CheckResult:
    min_disk_gb = int(os.getenv("TRAINRAIL_MIN_DISK_GB", "20"))
    usage = shutil.disk_usage("/")
    free_gb = usage.free / (1024**3)

    if free_gb >= min_disk_gb:
        return CheckResult(
            name="disk_space",
            passed=True,
            detail=f"Free disk: {free_gb:.1f} GB (min {min_disk_gb} GB)",
        )

    return CheckResult(
        name="disk_space",
        passed=False,
        detail=f"Low disk: {free_gb:.1f} GB free (min {min_disk_gb} GB)",
    )


def probe_network() -> CheckResult:
    endpoint = os.getenv("TRAINRAIL_ARTIFACT_ENDPOINT", "https://example.com")
    parsed = urlparse(endpoint)
    host = parsed.hostname
    port = parsed.port or (443 if parsed.scheme == "https" else 80)

    if not host:
        return CheckResult(name="network", passed=False, detail="Invalid artifact endpoint URL")

    try:
        with socket.create_connection((host, port), timeout=3):
            return CheckResult(
                name="network",
                passed=True,
                detail=f"Connected to artifact endpoint {host}:{port}",
            )
    except OSError as exc:
        return CheckResult(
            name="network",
            passed=False,
            detail=f"Unable to reach artifact endpoint {host}:{port} ({exc})",
        )
