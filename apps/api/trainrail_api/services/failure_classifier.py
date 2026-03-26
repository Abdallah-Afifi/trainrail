from collections.abc import Iterable

_SIGNATURE_RULES: list[dict] = [
    {
        "patterns": ["nccl", "unhandled system error", "socket timeout"],
        "category": "nccl_error",
        "confidence": 0.95,
        "remediation": "Validate NCCL env vars, node topology, network fabric, and interconnect permissions",
    },
    {
        "patterns": ["out of memory", "cuda out of memory", "oom"],
        "category": "oom",
        "confidence": 0.92,
        "remediation": "Reduce batch size or sequence length, or enable gradient checkpointing",
    },
    {
        "patterns": ["cuda error", "driver/library version mismatch", "invalid device function"],
        "category": "cuda_mismatch",
        "confidence": 0.9,
        "remediation": "Verify CUDA runtime, driver version, and framework compatibility",
    },
    {
        "patterns": ["tokenizer", "sentencepiece", "vocab"],
        "category": "tokenization_error",
        "confidence": 0.86,
        "remediation": "Check tokenizer files and ensure dataset text fields are valid",
    },
    {
        "patterns": ["dataset", "parquet", "json decode", "file not found"],
        "category": "dataset_error",
        "confidence": 0.82,
        "remediation": "Validate dataset URI, credentials, and schema consistency",
    },
]


def classify_failure(log_lines: Iterable[str]) -> dict:
    lines = [line.strip() for line in log_lines if line and line.strip()]

    for line in lines:
        lowered = line.lower()
        for rule in _SIGNATURE_RULES:
            if any(pattern in lowered for pattern in rule["patterns"]):
                return {
                    "category": rule["category"],
                    "remediation": rule["remediation"],
                    "confidence": rule["confidence"],
                    "source_snippet": line[:240],
                }

    fallback_snippet = lines[0][:240] if lines else "No logs captured"
    return {
        "category": "unknown_failure",
        "remediation": "Inspect full logs and rerun with debug verbosity for deeper diagnostics",
        "confidence": 0.2,
        "source_snippet": fallback_snippet,
    }
