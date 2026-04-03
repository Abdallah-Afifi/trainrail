"""
Tests for Feature 4: Environment Abstraction Layer (Track B)
Tests recommend_environment, analyze_profile_drift, and environment presets.
"""

import json
from datetime import datetime, timedelta, timezone

from sqlmodel import Session, select, delete

from trainrail_api.db import engine, init_db
from trainrail_api.models.environment_preset import EnvironmentPreset
from trainrail_api.models.environment_profile import EnvironmentProfile
from trainrail_api.models.environment_profile_version import EnvironmentProfileVersion
from trainrail_api.models.environment_validation_record import EnvironmentValidationRecord
from trainrail_api.schemas.environments import (
    EnvironmentRecommendationRequest,
    EnvironmentRecommendationResponse,
    ProfileDriftAnalysisResponse,
)
from trainrail_api.services.environment_recommender import (
    recommend_environment,
    analyze_profile_drift,
    list_environment_presets,
    _calculate_required_vram,
    _get_min_hardware_tier,
)


class TestEnvironmentPresetModel:
    """Test EnvironmentPreset model creation and storage."""

    def test_create_environment_preset(self):
        """Test creating and persisting an EnvironmentPreset."""
        init_db()
        with Session(engine) as session:
            preset = EnvironmentPreset(
                name="tier-2-pytorch-gpu",
                description="PyTorch on single GPU (8-24GB VRAM)",
                hardware_tier="TESTING",
                framework="pytorch",
                framework_version="2.2",
                cuda_version="12.1",
                python_version="3.11",
                min_ram_gb=4,
                recommended_ram_gb=8,
                min_vram_gb=8,
                recommended_vram_gb=24,
                num_gpus=1,
                supports_distributed=False,
                package_constraints_json=json.dumps({
                    "torch": ">=2.2,<2.3",
                    "transformers": ">=4.30"
                }),
                compatible_executors_json=json.dumps(["container", "local"]),
                compatible_templates_json=json.dumps(["sft", "dpo"]),
            )
            
            session.add(preset)
            session.commit()
            session.refresh(preset)
            
            # Verify stored correctly
            stored = session.exec(
                select(EnvironmentPreset).where(EnvironmentPreset.id == preset.id)
            ).first()
            
            assert stored is not None
            assert stored.name == "tier-2-pytorch-gpu"
            assert stored.hardware_tier == "TESTING"
            assert stored.is_active is True


class TestRecommendationLogic:
    """Test model family → resource requirement mapping."""

    def test_calculate_required_vram_lora(self):
        """Test VRAM calculation for LoRA training."""
        # Llama-2-7b with LoRA should require ~10GB
        vram = _calculate_required_vram("llama-2-7b", "sft", "lora")
        assert vram == 10.0  # lora_vram_gb for llama-2-7b
    
    def test_calculate_required_vram_qlora(self):
        """Test VRAM calculation for QLoRA training."""
        # Llama-2-7b with QLoRA should require ~6GB
        vram = _calculate_required_vram("llama-2-7b", "sft", "qlora")
        assert vram == 6.0
    
    def test_calculate_required_vram_full_finetune(self):
        """Test VRAM calculation for full fine-tune."""
        # Llama-2-7b full fine-tune should require ~16GB
        vram = _calculate_required_vram("llama-2-7b", "sft", "full_finetune")
        assert vram == 16.0
    
    def test_calculate_required_vram_dpo_multiplier(self):
        """Test that DPO adds 2x VRAM multiplier."""
        # DPO requires reference + policy model, so 2x multiplier
        sft_vram = _calculate_required_vram("llama-2-7b", "sft", "qlora")
        dpo_vram = _calculate_required_vram("llama-2-7b", "dpo", "qlora")
        
        assert dpo_vram == sft_vram * 2.0  # Should be 12GB for QLoRA + 2x
        assert dpo_vram == 12.0
    
    def test_get_min_hardware_tier_llama_7b(self):
        """Test that Llama-2-7b minimum tier is TESTING."""
        tier = _get_min_hardware_tier("llama-2-7b")
        assert tier == "TESTING"
    
    def test_get_min_hardware_tier_llama_70b(self):
        """Test that Llama-2-70b minimum tier is PRODUCTION."""
        tier = _get_min_hardware_tier("llama-2-70b")
        assert tier == "PRODUCTION"


class TestEnvironmentRecommendation:
    """Test the recommend_environment service."""

    @staticmethod
    def _create_sample_presets(session: Session) -> list[str]:
        """Create sample presets for testing."""
        presets_data = [
            {
                "name": "tier-1-dev-cpu",
                "tier": "DEVELOPMENT",
                "framework": "pytorch",
                "vram_gb": None,
                "templates": ["sft"],
                "executors": ["local"],
            },
            {
                "name": "tier-2-test-gpu",
                "tier": "TESTING",
                "framework": "pytorch",
                "vram_gb": 24,
                "templates": ["sft", "dpo"],
                "executors": ["container", "local"],
            },
            {
                "name": "tier-3-prod-multi-gpu",
                "tier": "PRODUCTION",
                "framework": "pytorch",
                "vram_gb": 80,
                "templates": ["sft", "dpo"],
                "executors": ["container"],
            },
        ]
        
        preset_ids = []
        for data in presets_data:
            preset = EnvironmentPreset(
                name=data["name"],
                description=f"Preset for {data['tier']}",
                hardware_tier=data["tier"],
                framework=data["framework"],
                framework_version="2.2",
                cuda_version="12.1" if data["vram_gb"] else "cpu",
                python_version="3.11",
                min_ram_gb=2 if data["tier"] == "DEVELOPMENT" else 4,
                recommended_ram_gb=4 if data["tier"] == "DEVELOPMENT" else 8,
                min_vram_gb=None if data["vram_gb"] is None else data["vram_gb"] // 2,
                recommended_vram_gb=data["vram_gb"],
                num_gpus=0 if data["vram_gb"] is None else 1,
                compatible_executors_json=json.dumps(data["executors"]),
                compatible_templates_json=json.dumps(data["templates"]),
            )
            session.add(preset)
            preset_ids.append(preset.id)
        
        session.commit()
        return preset_ids
    
    def test_recommend_sft_qlora_llama_7b(self):
        """Test recommendation for SFT LoRA with Llama-2-7b."""
        init_db()
        with Session(engine) as session:
            self._create_sample_presets(session)
            
            request = EnvironmentRecommendationRequest(
                model_family="llama-2-7b",
                recipe_type="sft",
                dataset_size=10000,
                training_strategy="lora",
                preferred_executor="container",
            )
            
            response = recommend_environment(session, request)
            
            assert response is not None
            assert response.model_family == "llama-2-7b"
            assert response.recipe_type == "sft"
            assert len(response.recommended_profiles) > 0
            # Should recommend tier-2 or tier-3 (not CPU-only tier-1)
            assert response.recommended_profiles[0].hardware_tier in ["TESTING", "PRODUCTION"]
    
    def test_recommend_dpo_large_model(self):
        """Test recommendation for DPO with larger model."""
        init_db()
        with Session(engine) as session:
            self._create_sample_presets(session)
            
            request = EnvironmentRecommendationRequest(
                model_family="llama-2-70b",
                recipe_type="dpo",
                dataset_size=100000,
                training_strategy="lora",
                preferred_executor=None,
            )
            
            response = recommend_environment(session, request)
            
            assert response is not None
            assert response.recipe_type == "dpo"
            # 70B model with DPO should recommend tier-3
            if response.recommended_profiles:
                assert response.recommended_profiles[0].hardware_tier == "PRODUCTION"
    
    def test_no_matching_presets(self):
        """Test when no presets exist in database."""
        init_db()
        with Session(engine) as session:
            # Clear all presets to simulate empty database
            session.exec(delete(EnvironmentPreset))
            session.commit()
            
            request = EnvironmentRecommendationRequest(
                model_family="llama-2-7b",
                recipe_type="sft",
                dataset_size=10000,
                training_strategy="lora",
                preferred_executor=None,
            )
            
            response = recommend_environment(session, request)
            
            assert response is not None
            assert len(response.recommended_profiles) == 0
            assert len(response.resource_errors) > 0


class TestProfileDriftDetection:
    """Test profile drift analysis."""

    @staticmethod
    def _create_profile_with_validation_history(session: Session):
        """Create a profile with historical validation records to show clear drift."""
        # Create profile and version
        profile = EnvironmentProfile(name="test-profile", description="Test profile")
        session.add(profile)
        session.commit()
        
        version = EnvironmentProfileVersion(
            profile_id=profile.id,
            version_label="v1.0",
            framework="pytorch-2.2",
            cuda_version="12.1",
            python_version="3.11",
            content_hash="abc123",
        )
        session.add(version)
        session.commit()
        
        # Add validation records with clear drift pattern
        # Records will be ordered DESC by validated_at, so recent (0-3 days ago) come first
        now = datetime.now(timezone.utc)
        
        # Most recent 3 records (0-1 days ago): all FAIL - shows recent failures
        for i in range(3):
            record = EnvironmentValidationRecord(
                environment_profile_version_id=version.id,
                result="fail",
                score=20,
                checks_json=json.dumps([
                    {"name": "pytorch_version", "passed": False, "detail": "pytorch broke"},
                    {"name": "cuda_version", "passed": True, "detail": "cuda 12.1 ok"},
                ]),
                remediation_json=json.dumps(["Update PyTorch", "Check dependencies"]),
                validated_at=now - timedelta(hours=12-i),  # Most recent
            )
            session.add(record)
        
        # Middle 3 records (2-3 days ago): all PASS - shows earlier success
        for i in range(3):
            record = EnvironmentValidationRecord(
                environment_profile_version_id=version.id,
                result="pass",
                score=95,
                checks_json=json.dumps([
                    {"name": "pytorch_version", "passed": True, "detail": "pytorch 2.2 ok"},
                    {"name": "cuda_version", "passed": True, "detail": "cuda 12.1 ok"},
                ]),
                remediation_json="[]",
                validated_at=now - timedelta(days=2.5 - i*0.3),
            )
            session.add(record)
        
        # Older 5 records (5-7 days ago): all PASS
        for i in range(5):
            record = EnvironmentValidationRecord(
                environment_profile_version_id=version.id,
                result="pass",
                score=95,
                checks_json=json.dumps([
                    {"name": "pytorch_version", "passed": True, "detail": "pytorch 2.2 ok"},
                    {"name": "cuda_version", "passed": True, "detail": "cuda 12.1 ok"},
                ]),
                remediation_json="[]",
                validated_at=now - timedelta(days=5 + i),
            )
            session.add(record)
        
        session.commit()
        return profile.id, version.id
    
    def test_detect_profile_drift(self):
        """Test detection of profile drift from validation history."""
        init_db()
        with Session(engine) as session:
            profile_id, version_id = self._create_profile_with_validation_history(session)
            
            analysis = analyze_profile_drift(session, profile_id)
            
            assert analysis is not None
            assert analysis.drift_detected is True
            assert analysis.drift_confidence > 0.5
            assert analysis.likely_cause is not None
            assert len(analysis.remediation_steps) > 0
            # With more recent failures, current rate should be lower
            assert analysis.current_success_rate < analysis.previous_success_rate if analysis.previous_success_rate else True
    
    def test_no_drift_with_insufficient_data(self):
        """Test that drift analysis requires minimum records."""
        init_db()
        with Session(engine) as session:
            profile = EnvironmentProfile(name="brief-profile", description="Test")
            session.add(profile)
            session.commit()
            
            version = EnvironmentProfileVersion(
                profile_id=profile.id,
                version_label="v1.0",
                framework="pytorch",
                cuda_version="12.1",
                python_version="3.11",
                content_hash="xyz",
            )
            session.add(version)
            session.commit()
            
            # Add only 1 record (less than minimum of 3)
            record = EnvironmentValidationRecord(
                environment_profile_version_id=version.id,
                result="pass",
                score=90,
                checks_json="[]",
                remediation_json="[]",
            )
            session.add(record)
            session.commit()
            
            analysis = analyze_profile_drift(session, profile.id)
            
            assert analysis is not None
            assert analysis.drift_detected is False
            assert analysis.drift_confidence == 0.0


class TestListEnvironmentPresets:
    """Test listing and filtering presets."""

    def test_list_all_presets(self):
        """Test listing all active presets."""
        init_db()
        with Session(engine) as session:
            # Create presets
            for tier in ["DEVELOPMENT", "TESTING", "PRODUCTION"]:
                preset = EnvironmentPreset(
                    name=f"preset-{tier.lower()}",
                    description=f"Preset for {tier}",
                    hardware_tier=tier,
                    framework="pytorch",
                    framework_version="2.2",
                    cuda_version="12.1",
                    python_version="3.11",
                    min_ram_gb=2,
                    recommended_ram_gb=4,
                    min_vram_gb=None if tier == "DEVELOPMENT" else 8,
                    recommended_vram_gb=None if tier == "DEVELOPMENT" else 24,
                    num_gpus=0 if tier == "DEVELOPMENT" else 1,
                )
                session.add(preset)
            
            session.commit()
            
            presets = list_environment_presets(session)
            
            assert len(presets) >= 3
            assert all(p.is_active for p in presets)
    
    def test_filter_presets_by_tier(self):
        """Test filtering presets by hardware tier."""
        init_db()
        with Session(engine) as session:
            # Create presets for different tiers
            for tier in ["DEVELOPMENT", "TESTING"]:
                preset = EnvironmentPreset(
                    name=f"preset-{tier.lower()}",
                    description=f"Preset for {tier}",
                    hardware_tier=tier,
                    framework="pytorch",
                    framework_version="2.2",
                    cuda_version="12.1",
                    python_version="3.11",
                    min_ram_gb=2,
                    recommended_ram_gb=4,
                )
                session.add(preset)
            
            session.commit()
            
            testing_presets = list_environment_presets(session, hardware_tier="TESTING")
            
            assert all(p.hardware_tier == "TESTING" for p in testing_presets)
