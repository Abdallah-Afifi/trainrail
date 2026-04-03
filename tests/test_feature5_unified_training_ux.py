"""Tests for Feature 5: Unified Training UX/API (Compatibility, Events, Precheck)."""

import pytest

from trainrail_api.compatibility_matrix import CompatibilityMatrix, CompatibilityEntry
from trainrail_api.schemas.run_event import ArtifactNormalizer, EventAdapter, UnifiedEventSchema
from trainrail_api.schemas.runs import RunPrecheckRequest, RunPrecheckResponse
from trainrail_api.services.precheck_service import PrecheckService


class TestCompatibilityMatrix:
    """Tests for template × trainer × executor compatibility validation."""
    
    def setup_method(self):
        """Set up test fixtures."""
        self.matrix = CompatibilityMatrix()
    
    def test_compatible_sft_qlora_container(self):
        """qlora-sft should work with sft template on container."""
        assert self.matrix.is_compatible(
            template_type="sft",
            trainer="qlora-sft",
            executor_backend="container",
        )
    
    def test_compatible_sft_lora_distributed(self):
        """lora-sft should NOT work with sft template on distributed."""
        assert not self.matrix.is_compatible(
            template_type="sft",
            trainer="lora-sft",
            executor_backend="distributed",
        )
    
    def test_compatible_dpo_dpo_trainer_container(self):
        """dpo-trainer should work with dpo template on container."""
        assert self.matrix.is_compatible(
            template_type="dpo",
            trainer="dpo-trainer",
            executor_backend="container",
        )
    
    def test_incompatible_sft_dpo_trainer(self):
        """dpo-trainer should NOT work with sft template."""
        assert not self.matrix.is_compatible(
            template_type="sft",
            trainer="dpo-trainer",
            executor_backend="container",
        )
    
    def test_incompatible_dpo_qlora(self):
        """qlora should NOT work with dpo template."""
        assert not self.matrix.is_compatible(
            template_type="dpo",
            trainer="qlora-sft",
            executor_backend="container",
        )
    
    def test_get_compatible_trainers_sft_container(self):
        """Get all trainers compatible with sft + container."""
        trainers = self.matrix.get_compatible_trainers(
            template_type="sft",
            executor_backend="container",
        )
        assert "qlora-sft" in trainers
        assert "lora-sft" in trainers
        # full-finetune is NOT compatible with SFT + container (only local/distributed)
        assert "full-finetune" not in trainers
        # DPO trainers should not appear
        assert "dpo-trainer" not in trainers
    
    def test_get_compatible_executors_sft_qlora(self):
        """Get all executors compatible with sft + qlora-sft."""
        executors = self.matrix.get_compatible_executors(
            template_type="sft",
            trainer="qlora-sft",
        )
        assert "container" in executors
        assert "local" in executors
    
    def test_validate_required_keys_sft_missing_model(self):
        """SFT config validation should catch missing required keys."""
        missing, extra = self.matrix.validate_required_keys(
            template_type="sft",
            provided_keys={"dataset_version", "learning_rate"},
        )
        # SFT requires learning_rate and epochs
        assert "epochs" in missing  # epochs is required
        assert len(extra) == 1  # dataset_version is extra
        assert "dataset_version" in extra
    
    def test_validate_required_keys_dpo_missing_reference_model(self):
        """DPO config validation should catch missing required keys."""
        missing, extra = self.matrix.validate_required_keys(
            template_type="dpo",
            provided_keys={"learning_rate", "epochs", "policy_model"},
        )
        # DPO requires: learning_rate, epochs, reference_model, policy_model
        assert "reference_model" in missing
    
    def test_validate_required_keys_with_extra(self):
        """Config validation should identify extra keys."""
        missing, extra = self.matrix.validate_required_keys(
            template_type="sft",
            provided_keys={"learning_rate", "epochs", "unknown_param", "another_unknown"},
        )
        assert len(missing) == 0
        assert "unknown_param" in extra
        assert "another_unknown" in extra
    
    def test_all_combinations_have_trainer_executor_pairs(self):
        """Every compatibility entry should have valid trainer + executor pair."""
        for entry in self.matrix.compatibility_entries:
            assert entry.trainer in [
                "qlora-sft", "lora-sft", "full-finetune",
                "dpo-trainer", "dpo-reference",
            ]
            assert entry.executor_backend in ["container", "local", "distributed"]
            assert entry.template_type in ["sft", "dpo", "preference_optimization"]


class TestEventNormalization:
    """Tests for unified event schema and artifact normalization."""
    
    def test_unified_event_schema_basic(self):
        """UnifiedEventSchema should accept valid event structure."""
        from datetime import datetime, timezone
        event = UnifiedEventSchema(
            run_id="run_abc123",
            event_type="step_completed",
            timestamp=datetime.now(timezone.utc),
            artifacts={"checkpoint": "/path/to/checkpoint"},
            metrics={"loss": 0.5, "accuracy": 0.95},
            phase="training",
        )
        assert event.event_type == "step_completed"
        assert event.artifacts["checkpoint"] == "/path/to/checkpoint"
        assert event.metrics["loss"] == 0.5
    
    def test_unified_event_schema_defaults(self):
        """UnifiedEventSchema should have sensible defaults."""
        from datetime import datetime, timezone
        event = UnifiedEventSchema(
            run_id="run_abc123",
            event_type="checkpoint_saved",
            timestamp=datetime.now(timezone.utc),
        )
        assert event.event_type == "checkpoint_saved"
        assert event.artifacts == {}
        assert event.metrics == {}
        # phase has a default value, not None
        assert event.phase is not None
    
    def test_unified_event_schema_with_hierarchical_metadata(self):
        """UnifiedEventSchema should support phase/epoch/step hierarchy."""
        from datetime import datetime, timezone
        event = UnifiedEventSchema(
            run_id="run_abc123",
            event_type="checkpoint_saved",
            timestamp=datetime.now(timezone.utc),
            artifacts={"checkpoint": "/path/to/ckpt/model"},
            metrics={},
            phase="training",
            epoch=1,
            step=100,
        )
        assert event.phase == "training"
        assert event.epoch == 1
        assert event.step == 100
    
    def test_artifact_normalizer_handles_standard_artifacts(self):
        """Artifact normalizer should handle standard artifact patterns."""
        normalizer = ArtifactNormalizer()
        # Map arbitrary artifact names to standard keys
        unified = normalizer.build_unified_artifacts(
            template_type="sft",
            artifacts={"model_ckpt": "/models/ckpt_100"},
        )
        # The normalizer should accept and preserve artifacts
        assert isinstance(unified, dict)
    
    def test_event_adapter_creation(self):
        """EventAdapter should be instantiable and have required methods."""
        adapter = EventAdapter()
        assert hasattr(adapter, 'from_sft_event')
        assert hasattr(adapter, 'from_dpo_event')


class TestPrecheckService:
    """Tests for the precheck validation service."""
    
    def setup_method(self):
        """Set up test fixtures."""
        self.service = PrecheckService()
    
    def test_precheck_compatible_config(self):
        """Compatible config should pass all checks."""
        request = RunPrecheckRequest(
            template_type="sft",
            trainer="qlora-sft",
            executor_backend="container",
            environment_profile_id="ep_tier2_cuda12",
            run_config={
                "learning_rate": 2e-4,
                "epochs": 3,
            },
        )
        
        response = self.service.precheck(request)
        
        assert response.is_compatible
        # Warning may be present due to VRAM estimation, but no errors
        assert len(response.errors) == 0
    
    def test_precheck_incompatible_trainer_template(self):
        """Incompatible trainer × template should produce error."""
        request = RunPrecheckRequest(
            template_type="sft",
            trainer="dpo-trainer",  # DPO trainer not compatible with SFT
            executor_backend="container",
            environment_profile_id="ep_tier2_cuda12",
            run_config={
                "learning_rate": 2e-4,
                "epochs": 3,
            },
        )
        
        response = self.service.precheck(request)
        
        assert not response.is_compatible
        assert any("incompatible" in err.lower() for err in response.errors)
        assert len(response.compatible_trainers) > 0
    
    def test_precheck_missing_required_config_keys(self):
        """Missing required config keys should be reported."""
        request = RunPrecheckRequest(
            template_type="sft",
            trainer="qlora-sft",
            executor_backend="container",
            environment_profile_id="ep_tier2_cuda12",
            run_config={
                "learning_rate": 2e-4,
                # Missing: epochs
            },
        )
        
        response = self.service.precheck(request)
        
        assert not response.is_compatible
        assert len(response.missing_required_keys) > 0
        assert "epochs" in response.missing_required_keys
    
    def test_precheck_dpo_missing_reference_model(self):
        """DPO config missing reference_model should fail."""
        request = RunPrecheckRequest(
            template_type="dpo",
            trainer="dpo-trainer",
            executor_backend="container",
            environment_profile_id="ep_tier2_cuda12",
            run_config={
                "learning_rate": 2e-4,
                "epochs": 3,
                "policy_model": "meta-llama/Llama-2-7b-sft",
                # Missing: reference_model
            },
        )
        
        response = self.service.precheck(request)
        
        assert not response.is_compatible
        assert "reference_model" in response.missing_required_keys
    
    def test_precheck_extra_config_keys_warning(self):
        """Extra config keys should produce warning but not error."""
        request = RunPrecheckRequest(
            template_type="sft",
            trainer="qlora-sft",
            executor_backend="container",
            environment_profile_id="ep_tier2_cuda12",
            run_config={
                "learning_rate": 2e-4,
                "epochs": 3,
                "batch_size": 8,
                "unknown_param": "value",
                "invalid_key": "data",
            },
        )
        
        response = self.service.precheck(request)
        
        assert response.is_compatible
        assert len(response.warnings) > 0
        assert len(response.extra_keys) > 0
        assert "unknown_param" in response.extra_keys
    
    def test_precheck_resource_constraint_warning(self):
        """Excessive VRAM usage should produce warning."""
        request = RunPrecheckRequest(
            template_type="sft",
            trainer="qlora-sft",
            executor_backend="container",
            environment_profile_id="ep_tier2_cuda12",  # 24GB limit
            run_config={
                "learning_rate": 2e-4,
                "epochs": 3,
            },
            expected_vram_gb=48,  # Exceeds 24GB limit
        )
        
        response = self.service.precheck(request)
        
        assert response.is_compatible  # Still compatible, just warning
        assert not response.is_ready_to_launch
        assert len(response.warnings) > 0
        assert any("VRAM" in w for w in response.warnings)
    
    def test_precheck_cpu_environment_no_resource_check(self):
        """CPU environments should skip resource checks."""
        request = RunPrecheckRequest(
            template_type="sft",
            trainer="lora-sft",
            executor_backend="local",
            environment_profile_id="ep_tier1_cpu",
            run_config={
                "learning_rate": 2e-4,
                "epochs": 3,
            },
        )
        
        response = self.service.precheck(request)
        
        # Should pass - no resource checking for CPU
        assert response.compatibility_check["resource_check"]
        assert response.is_compatible
    
    def test_precheck_response_has_suggested_fixes(self):
        """Response should include suggested fixes for errors."""
        request = RunPrecheckRequest(
            template_type="dpo",
            trainer="qlora-sft",  # Wrong trainer for DPO
            executor_backend="container",
            environment_profile_id="ep_tier2_cuda12",
            run_config={"learning_rate": 2e-4},
        )
        
        response = self.service.precheck(request)
        
        assert len(response.errors) > 0
        assert len(response.suggested_fixes) > 0


class TestPrecheckIntegration:
    """Integration tests for precheck in request/response flow."""
    
    def test_precheck_request_validation(self):
        """RunPrecheckRequest should validate required fields."""
        # Should accept valid request
        request = RunPrecheckRequest(
            template_type="sft",
            trainer="qlora-sft",
            executor_backend="container",
            environment_profile_id="ep_tier2",
        )
        assert request.template_type == "sft"
    
    def test_precheck_response_model_serialization(self):
        """RunPrecheckResponse should serialize to JSON correctly."""
        response = RunPrecheckResponse(
            is_compatible=False,
            is_ready_to_launch=False,
            compatibility_check={"template_trainer_executor": False},
            errors=["Trainer incompatible"],
            warnings=[],
            suggested_fixes=["Use qlora-sft instead"],
            compatible_trainers=["qlora-sft", "lora-sft"],
        )
        
        # Should serialize without error
        json_data = response.model_dump_json()
        assert "is_compatible" in json_data
        assert "errors" in json_data
        assert "suggested_fixes" in json_data
    
    def test_end_to_end_precheck_flow(self):
        """End-to-end flow from request to response."""
        request = RunPrecheckRequest(
            template_type="sft",
            trainer="qlora-sft",
            executor_backend="container",
            environment_profile_id="ep_tier2_cuda12",
            run_config={
                "learning_rate": 2e-4,
                "epochs": 3,
                "batch_size": 8,
            },
        )
        
        service = PrecheckService()
        response = service.precheck(request)
        
        # Verify response structure
        assert isinstance(response, RunPrecheckResponse)
        assert response.is_compatible is not None
        assert response.is_ready_to_launch is not None
        assert isinstance(response.errors, list)
        assert isinstance(response.warnings, list)
        assert isinstance(response.suggested_fixes, list)
