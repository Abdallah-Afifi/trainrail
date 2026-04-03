"""
Environment Recommender Service (Feature 4 - Track B)
Provides hardware-tier recommendations based on model, recipe, and training strategy.
Implements profile drift detection from validation history.
"""

import json
import os
from datetime import datetime, timedelta, timezone
from statistics import mean, median
from zipfile import BadZipFile, ZipFile

from sqlmodel import Session, select, func

from trainrail_api.models.environment_preset import EnvironmentPreset
from trainrail_api.models.environment_profile_version import EnvironmentProfileVersion
from trainrail_api.models.environment_validation_record import EnvironmentValidationRecord
from trainrail_api.schemas.environments import (
    EnvironmentRecommendationRequest,
    EnvironmentRecommendationResponse,
    RecommendedProfileInfo,
    ProfileDriftAnalysisResponse,
)


# ─────────────────────────────────────────────────────────
#  Model Family → Resource Requirements Mapping
# ─────────────────────────────────────────────────────────

MODEL_FAMILY_PROFILES = {
    "llama-2-7b": {
        "base_vram_gb": 16,  # Minimum for full fine-tune
        "lora_vram_gb": 10,
        "qlora_vram_gb": 6,
        "min_hardware_tier": "TESTING",  # Tier 2 minimum
        "notes": "7B model, moderate VRAM needs"
    },
    "llama-2-13b": {
        "base_vram_gb": 24,
        "lora_vram_gb": 16,
        "qlora_vram_gb": 8,
        "min_hardware_tier": "TESTING",
        "notes": "13B model, requires Tier 2+"
    },
    "llama-2-70b": {
        "base_vram_gb": 80,
        "lora_vram_gb": 48,
        "qlora_vram_gb": 24,
        "min_hardware_tier": "PRODUCTION",
        "notes": "70B model, requires powerful GPU or multi-GPU"
    },
    "mistral-7b": {
        "base_vram_gb": 14,
        "lora_vram_gb": 8,
        "qlora_vram_gb": 5,
        "min_hardware_tier": "TESTING",
        "notes": "Efficient 7B model"
    },
    "code-llama-7b": {
        "base_vram_gb": 16,
        "lora_vram_gb": 10,
        "qlora_vram_gb": 6,
        "min_hardware_tier": "TESTING",
        "notes": "Code-optimized, similar size to Llama 7B"
    },
}

# Recipe-specific multipliers
RECIPE_VRAM_MULTIPLIERS = {
    "sft": 1.0,  # Standard fine-tuning
    "dpo": 2.0,  # Requires reference model + policy model in memory
    "preference_optimization": 2.5,  # Even more memory intensive
}


def _calculate_required_vram(
    model_family: str,
    recipe_type: str,
    training_strategy: str,
) -> float:
    """Calculate required VRAM based on model, recipe, and training strategy."""
    model_spec = MODEL_FAMILY_PROFILES.get(model_family, {})
    
    if training_strategy == "qlora":
        base_vram = model_spec.get("qlora_vram_gb", 8)
    elif training_strategy == "lora":
        base_vram = model_spec.get("lora_vram_gb", 12)
    else:  # full_finetune
        base_vram = model_spec.get("base_vram_gb", 16)
    
    # Apply recipe multiplier
    recipe_mult = RECIPE_VRAM_MULTIPLIERS.get(recipe_type, 1.0)
    
    return base_vram * recipe_mult


def _get_min_hardware_tier(model_family: str) -> str:
    """Get minimum viable hardware tier for a model family."""
    return MODEL_FAMILY_PROFILES.get(model_family, {}).get("min_hardware_tier", "TESTING")


def recommend_environment(
    session: Session,
    request: EnvironmentRecommendationRequest,
) -> EnvironmentRecommendationResponse | None:
    """
    Recommend environment presets based on model, recipe, and training strategy.
    Returns ranked list of presets (best first).
    """
    
    # Calculate resource requirements
    dataset_size = _resolve_dataset_size(request)
    required_vram = _calculate_required_vram(
        request.model_family,
        request.recipe_type,
        request.training_strategy,
    )
    required_ram_gb = _required_ram_gb(request.recipe_type, request.training_strategy, dataset_size)
    required_cpu_count = _required_cpu_count(dataset_size)
    min_tier = _get_min_hardware_tier(request.model_family)
    
    # Tier ranking (higher is more powerful)
    tier_rank = {
        "DEVELOPMENT": 0,
        "TESTING": 1,
        "PRODUCTION": 2,
    }
    min_tier_rank = tier_rank.get(min_tier, 1)
    
    # Fetch active presets matching criteria
    presets = list(
        session.exec(
            select(EnvironmentPreset).where(
                EnvironmentPreset.is_active == True,
            )
        )
    )
    
    # Filter and score presets
    candidates = []
    for preset in presets:
        preset_rank = tier_rank.get(preset.hardware_tier, 0)
        
        # Must meet minimum tier
        if preset_rank < min_tier_rank:
            continue
        
        # Must support the recipe type
        try:
            compatible_templates = json.loads(preset.compatible_templates_json)
        except (json.JSONDecodeError, TypeError):
            compatible_templates = []
        
        if request.recipe_type not in compatible_templates:
            continue
        
        # Must support preferred executor if specified
        if request.preferred_executor:
            try:
                compatible_executors = json.loads(preset.compatible_executors_json)
            except (json.JSONDecodeError, TypeError):
                compatible_executors = []
            
            if request.preferred_executor not in compatible_executors:
                continue
        
        # Calculate score based on fit
        score = 0
        reason = ""
        warnings = []
        errors = []
        
        # Check VRAM fit
        if preset.recommended_vram_gb:
            if preset.recommended_vram_gb >= required_vram:
                score += 100  # Excellent fit
                reason = f"Has {preset.recommended_vram_gb}GB VRAM, needed {required_vram:.1f}GB"
            elif preset.recommended_vram_gb >= required_vram * 0.8:
                score += 75  # Good fit
                reason = f"Close fit: {preset.recommended_vram_gb}GB available, {required_vram:.1f}GB needed"
                warnings.append(f"VRAM may be tight: {preset.recommended_vram_gb}GB vs {required_vram:.1f}GB required")
            else:
                score += 0  # Poor fit, but include with warning
                warnings.append(f"Insufficient VRAM: {preset.recommended_vram_gb}GB available, {required_vram:.1f}GB needed")

        # Check RAM fit
        if preset.recommended_ram_gb >= required_ram_gb:
            score += 30
        elif preset.min_ram_gb >= required_ram_gb:
            score += 15
            warnings.append(
                f"RAM is minimum-fit: required {required_ram_gb}GB, recommended {preset.recommended_ram_gb}GB"
            )
        else:
            errors.append(
                f"Insufficient RAM: required {required_ram_gb}GB, preset minimum is {preset.min_ram_gb}GB"
            )

        # Check CPU fit
        if preset.recommended_cpu_count >= required_cpu_count:
            score += 20
        elif preset.min_cpu_count >= required_cpu_count:
            score += 10
            warnings.append(
                f"CPU is minimum-fit: required {required_cpu_count}, recommended {preset.recommended_cpu_count}"
            )
        else:
            errors.append(
                f"Insufficient CPU: required {required_cpu_count}, preset minimum is {preset.min_cpu_count}"
            )
        
        # Rank by tier preference
        score += (100 - preset_rank * 20)  # Prefer lower tier if it fits
        
        candidates.append({
            "preset": preset,
            "score": score,
            "reason": reason,
            "warnings": warnings,
            "errors": errors,
        })
    
    if not candidates:
        # No matching presets found
        return EnvironmentRecommendationResponse(
            model_family=request.model_family,
            recipe_type=request.recipe_type,
            training_strategy=request.training_strategy,
            recommended_profiles=[],
            reasoning="No compatible presets found matching your criteria",
            resource_errors=[
                f"No presets found for {request.model_family} with {request.recipe_type} recipe"
            ],
        )
    
    # Sort by score (highest first)
    candidates.sort(key=lambda x: x["score"], reverse=True)
    
    # Build response
    recommended_profiles = [
        RecommendedProfileInfo(
            preset_id=c["preset"].id,
            name=c["preset"].name,
            hardware_tier=c["preset"].hardware_tier,
            reason=c["reason"],
        )
        for c in candidates[:3]  # Top 3 recommendations
    ]
    
    all_warnings = []
    all_errors = []
    for c in candidates[:3]:
        all_warnings.extend(c["warnings"])
        all_errors.extend(c["errors"])
    
    reasoning = (
        f"Recommendation based on {request.model_family} ({required_vram:.1f}GB VRAM required) "
        f"with {request.recipe_type} recipe using {request.training_strategy} strategy. "
        f"Minimum hardware tier: {min_tier}. "
        f"Dataset size used for sizing: {dataset_size if dataset_size is not None else 'not provided'}"
    )
    
    return EnvironmentRecommendationResponse(
        model_family=request.model_family,
        recipe_type=request.recipe_type,
        training_strategy=request.training_strategy,
        recommended_profiles=recommended_profiles,
        reasoning=reasoning,
        resource_warnings=all_warnings,
        resource_errors=all_errors,
    )


def _resolve_dataset_size(request: EnvironmentRecommendationRequest) -> int | None:
    if request.dataset_size is not None:
        return max(1, request.dataset_size)

    if not request.dataset_file_path:
        return None

    try:
        bytes_size = _dataset_bytes_from_path(request.dataset_file_path)
    except OSError:
        return None

    # Coarse estimate: assume ~1KB/sample for text-oriented training corpora.
    return max(1, int(bytes_size / 1024))


def _dataset_bytes_from_path(path: str) -> int:
    lowered = path.lower()
    if lowered.endswith(".zip"):
        try:
            with ZipFile(path, "r") as zf:
                return sum(item.file_size for item in zf.infolist())
        except BadZipFile as exc:
            raise OSError("Invalid zip file") from exc

    return os.path.getsize(path)


def _required_ram_gb(recipe_type: str, training_strategy: str, dataset_size: int | None) -> int:
    base = 16
    if recipe_type in {"dpo", "preference_optimization"}:
        base += 8
    if training_strategy == "full_finetune":
        base += 8
    if dataset_size is not None and dataset_size >= 100_000:
        base += 8
    return base


def _required_cpu_count(dataset_size: int | None) -> int:
    if dataset_size is None:
        return 4
    if dataset_size >= 200_000:
        return 12
    if dataset_size >= 50_000:
        return 8
    return 4


def analyze_profile_drift(
    session: Session,
    profile_id: str,
) -> ProfileDriftAnalysisResponse | None:
    """
    Analyze profile drift by comparing validation success rates before/after.
    Detects when validation success drops suddenly (indicating environment drift).
    """
    
    # Import here to avoid circular dependency
    from trainrail_api.models.environment_profile import EnvironmentProfile
    
    # Get the profile and its versions
    profile_versions = list(
        session.exec(
            select(EnvironmentProfileVersion)
            .where(EnvironmentProfileVersion.profile_id == profile_id)
            .order_by(EnvironmentProfileVersion.created_at.desc())
        )
    )
    
    if not profile_versions:
        return None
    
    # Fetch the profile to get its human-readable name
    profile = session.exec(
        select(EnvironmentProfile).where(EnvironmentProfile.id == profile_id)
    ).first()
    profile_name = profile.name if profile else profile_id
    
    # Get all version IDs
    version_ids = [v.id for v in profile_versions]
    
    # Fetch validation records for the last 7 days
    seven_days_ago = datetime.now(timezone.utc) - timedelta(days=7)
    validation_records = list(
        session.exec(
            select(EnvironmentValidationRecord)
            .where(
                EnvironmentValidationRecord.environment_profile_version_id.in_(version_ids),
                EnvironmentValidationRecord.validated_at >= seven_days_ago,
            )
            .order_by(EnvironmentValidationRecord.validated_at.desc())
        )
    )
    
    if len(validation_records) < 3:  # Need minimum data to assess drift
        # Calculate actual success rate from available records
        pass_records = [r for r in validation_records if r.result == "pass"]
        current_success_rate = len(pass_records) / len(validation_records) if validation_records else 0.0
        
        return ProfileDriftAnalysisResponse(
            profile_id=profile_id,
            profile_name=profile_name,
            total_validations_7d=len(validation_records),
            current_success_rate=current_success_rate,
            drift_detected=False,
            drift_confidence=0.0,
            validation_records_7d=len(validation_records),
        )
    
    # Calculate success rates: current (last 3) vs earlier (next 3)
    pass_records = [r for r in validation_records if r.result == "pass"]
    fail_records = [r for r in validation_records if r.result == "fail"]
    
    current_success_rate = len(pass_records) / len(validation_records)
    
    # Detect drift: sudden drop in success rate
    drift_detected = False
    drift_confidence = 0.0
    likely_cause = None
    remediation_steps = []
    previous_success_rate = None
    
    if len(validation_records) >= 7:
        # Split: last 3 vs earlier 3 (allowing for overlaps)
        recent = validation_records[:3]
        earlier = validation_records[3:6]
        
        if recent and earlier:
            recent_pass = sum(1 for r in recent if r.result == "pass")
            recent_rate = recent_pass / len(recent)
            
            earlier_pass = sum(1 for r in earlier if r.result == "pass")
            earlier_rate = earlier_pass / len(earlier)
            
            previous_success_rate = earlier_rate
            
            # Drift threshold: drop of 15% or more
            rate_drop = earlier_rate - recent_rate
            if rate_drop >= 0.15:
                drift_detected = True
                drift_confidence = min(0.95, 0.5 + rate_drop)  # Higher drops = higher confidence
                
                likely_cause = _diagnose_drift_cause(recent, earlier)
                remediation_steps = _suggest_drift_remediation(likely_cause)
    
    return ProfileDriftAnalysisResponse(
        profile_id=profile_id,
        profile_name=profile_name,
        total_validations_7d=len(validation_records),
        current_success_rate=current_success_rate,
        previous_success_rate=previous_success_rate,
        drift_detected=drift_detected,
        drift_confidence=drift_confidence,
        likely_cause=likely_cause,
        remediation_steps=remediation_steps,
        validation_records_7d=len(validation_records),
    )


def _diagnose_drift_cause(recent_records: list, earlier_records: list) -> str:
    """
    Infer likely cause of drift from validation failures.
    This is a heuristic analysis based on failure patterns.
    """
    
    recent_checks = []
    earlier_checks = []
    
    for r in recent_records:
        if r.checks_json:
            try:
                checks = json.loads(r.checks_json)
                recent_checks.extend(checks)
            except json.JSONDecodeError:
                # Malformed JSON in checks - skip this record for cause analysis
                continue
    
    for r in earlier_records:
        if r.checks_json:
            try:
                checks = json.loads(r.checks_json)
                earlier_checks.extend(checks)
            except json.JSONDecodeError:
                # Malformed JSON in checks - skip this record for cause analysis
                continue
    
    # Check for common drift patterns
    recent_failures = [c for c in recent_checks if not c.get("passed", True)]
    
    if any("cuda" in str(c).lower() for c in recent_failures):
        return "cuda:11.8 compatibility may have degraded; check PyTorch/CUDA pairing"
    elif any("torch" in str(c).lower() for c in recent_failures):
        return "PyTorch version conflict with newer dependencies"
    elif any("memory" in str(c).lower() or "oom" in str(c).lower() for c in recent_failures):
        return "GPU memory constraints; profile may need hardware upgrade"
    else:
        return "Environment drift detected; recommend full validation rerun"


def _suggest_drift_remediation(likely_cause: str | None) -> list[str]:
    """Generate remediation steps based on likely cause."""
    
    if likely_cause is None:
        return ["Review recent package updates", "Run full validation suite"]
    
    if "cuda" in likely_cause.lower():
        return [
            "Verify CUDA toolkit version matches PyTorch requirements",
            "Update to compatible PyTorch version for your CUDA version",
            "Test with 'pytorch cuda compatibility checker' tool",
        ]
    elif "torch" in likely_cause.lower():
        return [
            "Pin PyTorch version to last known-good version",
            "Review transformers/huggingface-hub version compatibility",
            "Run unit tests against your training code",
        ]
    elif "memory" in likely_cause.lower():
        return [
            "Reduce batch size for current hardware",
            "Consider migration to higher-tier preset",
            "Enable gradient checkpointing to reduce memory",
        ]
    else:
        return [
            "Review validation history for failure patterns",
            "Check system logs for runtime errors",
            "Consider refreshing profile with new base image"
        ]


def list_environment_presets(
    session: Session,
    hardware_tier: str | None = None,
    is_active: bool = True,
) -> list[EnvironmentPreset]:
    """List available environment presets, optionally filtered by tier."""
    
    query = select(EnvironmentPreset).where(EnvironmentPreset.is_active == is_active)
    
    if hardware_tier:
        query = query.where(EnvironmentPreset.hardware_tier == hardware_tier)
    
    return list(session.exec(query.order_by(EnvironmentPreset.created_at.desc())))
