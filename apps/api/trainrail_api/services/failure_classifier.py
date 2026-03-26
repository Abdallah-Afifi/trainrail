from collections.abc import Iterable

_SIGNATURE_MAP: list[tuple[str, str, str]] = [
    (
        "nccl",
        "nccl_error",
        "Validate NCCL env vars, node topology, and interconnect permissions",
    ),
    (
        "out of memory",
        "oom",
        "Reduce batch size or sequence length, or enable gradient checkpointing",
    ),
    (
        "cuda error",
        "cuda_mismatch",
        "Verify CUDA runtime, driver version, and framework compatibility",
    ),
    (
        "tokenizer",
        "tokenization_error",
        "Check tokenizer files and ensure dataset text fields are valid",
    ),
    (
        "dataset",
        "dataset_error",
        "Validate dataset URI, credentials, and schema consistency",
    ),
]


def classify_failure(log_lines: Iterable[str]) -> tuple[str, str]:
    for line in log_lines:
        lowered = line.lower()
        for signature, category, remediation in _SIGNATURE_MAP:
            if signature in lowered:
                return category, remediation

    return (
        "unknown_failure",
        "Inspect full logs and rerun with debug verbosity for deeper diagnostics",
    )
