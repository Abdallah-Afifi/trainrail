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
    lowered_lines = [line.lower() for line in lines]

    ranked: list[dict] = []
    for rule in _SIGNATURE_RULES:
        match_count = 0
        for lowered in lowered_lines:
            if any(pattern in lowered for pattern in rule["patterns"]):
                match_count += 1
        if match_count == 0:
            continue

        score = round(min(0.99, (rule["confidence"] * (1 + (match_count - 1) * 0.15))), 3)
        ranked.append(
            {
                "category": rule["category"],
                "confidence": score,
                "remediation": rule["remediation"],
                "match_count": match_count,
            }
        )

    ranked.sort(key=lambda item: item["confidence"], reverse=True)
    ranked = ranked[:3]

    if ranked:
        primary = ranked[0]
        source_snippet = _first_matching_snippet(lines, primary["category"])
        return {
            "category": primary["category"],
            "remediation": primary["remediation"],
            "confidence": primary["confidence"],
            "source_snippet": source_snippet,
            "ranked_suggestions": ranked,
        }

    fallback_snippet = lines[0][:240] if lines else "No logs captured"
    return {
        "category": "unknown_failure",
        "remediation": "Inspect full logs and rerun with debug verbosity for deeper diagnostics",
        "confidence": 0.2,
        "source_snippet": fallback_snippet,
        "ranked_suggestions": [
            {
                "category": "unknown_failure",
                "confidence": 0.2,
                "remediation": "Inspect full logs and rerun with debug verbosity for deeper diagnostics",
                "match_count": 0,
            }
        ],
    }


def _first_matching_snippet(lines: list[str], category: str) -> str:
    rule = next((item for item in _SIGNATURE_RULES if item["category"] == category), None)
    if not rule:
        return lines[0][:240] if lines else "No logs captured"

    for line in lines:
        lowered = line.lower()
        if any(pattern in lowered for pattern in rule["patterns"]):
            return line[:240]
    return lines[0][:240] if lines else "No logs captured"
