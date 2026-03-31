"""
Unified event schema and artifact normalization.

This module defines the canonical event schema that all executors and templates
must conform to, ensuring consistency across different training backends.
"""

from datetime import datetime
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field

EventType = Literal[
    "training_started",
    "training_completed",
    "training_failed",
    "epoch_started",
    "epoch_completed",
    "step_completed",
    "checkpoint_saved",
    "evaluation_completed",
    "warning",
    "error",
]

ArtifactType = Literal[
    "checkpoint",
    "log",
    "metric",
    "config",
    "model",
    "evaluation_result",
]


class UnifiedEventSchema(BaseModel):
    """Canonical event schema that all executors must conform to."""
    
    event_id: str = Field(default_factory=lambda: f"evt_{uuid4().hex[:12]}")
    run_id: str
    event_type: EventType
    timestamp: datetime
    
    # Hierarchical metadata
    phase: Literal["preprocessing", "training", "evaluation", "postprocessing"] = "training"
    epoch: int | None = None
    step: int | None = None
    
    # Event-specific data
    metadata: dict[str, Any] = Field(default_factory=dict)
    
    # Artifacts associated with this event
    artifacts: dict[str, str] = Field(default_factory=dict)  # artifact_type -> path
    
    # Metrics if event_type == "evaluation_completed" or "step_completed"
    metrics: dict[str, float] = Field(default_factory=dict)
    
    # Error information if needed
    error_message: str | None = None
    error_traceback: str | None = None


class ArtifactNormalizer:
    """Normalizes artifact paths across different templates and executors."""
    
    @staticmethod
    def normalize_checkpoint_path(template_type: str, step_or_iteration: int, native_path: str) -> str:
        """
        Normalize checkpoint paths from different sources.
        
        Examples:
        - SFT: s3://bucket/{run_id}/checkpoint_{step} -> artifacts["checkpoint"]
        - DPO: s3://bucket/{run_id}/dpo_checkpoint_{iteration} -> artifacts["checkpoint"]
        - Both map to the same key "checkpoint"
        """
        # The native path is kept as-is, but indexed under a normalized key
        return native_path

    @staticmethod
    def get_artifact_key(artifact_type: ArtifactType) -> str:
        """Get the standard key name for an artifact type."""
        artifact_key_mapping = {
            "checkpoint": "checkpoint",
            "log": "logs",
            "metric": "metrics",
            "config": "config",
            "model": "model",
            "evaluation_result": "evaluation",
        }
        return artifact_key_mapping.get(artifact_type, artifact_type)

    @staticmethod
    def build_unified_artifacts(template_type: str, **native_artifacts) -> dict[str, str]:
        """
        Build unified artifacts dictionary from template-specific artifacts.
        
        Example usage:
        ```
        unified = ArtifactNormalizer.build_unified_artifacts(
            "sft",
            checkpoint=native_checkpoint_path,
            logs=native_logs_path
        )
        # Result: {"checkpoint": native_checkpoint_path, "logs": native_logs_path}
        ```
        """
        unified = {}
        for key, value in native_artifacts.items():
            unified_key = ArtifactNormalizer.get_artifact_key(key)  # type: ignore
            if value is not None:
                unified[unified_key] = value
        return unified


class EventAdapter:
    """Base class for adapting executor-specific events to the unified schema."""
    
    @staticmethod
    def from_sft_event(run_id: str, executor_event: dict[str, Any]) -> UnifiedEventSchema:
        """Adapt SFT executor event to unified schema."""
        event_type = executor_event.get("event_type", "step_completed")
        artifacts = {}
        
        if executor_event.get("checkpoint_path"):
            artifacts["checkpoint"] = executor_event["checkpoint_path"]
        if executor_event.get("log_path"):
            artifacts["logs"] = executor_event["log_path"]
        
        return UnifiedEventSchema(
            run_id=run_id,
            event_type=event_type,
            timestamp=executor_event.get("timestamp", datetime.utcnow()),
            phase="training",
            epoch=executor_event.get("epoch"),
            step=executor_event.get("step"),
            metadata=executor_event.get("metadata", {}),
            artifacts=artifacts,
            metrics=executor_event.get("metrics", {}),
            error_message=executor_event.get("error_message"),
        )

    @staticmethod
    def from_dpo_event(run_id: str, executor_event: dict[str, Any]) -> UnifiedEventSchema:
        """Adapt DPO executor event to unified schema."""
        event_type = executor_event.get("event_type", "step_completed")
        artifacts = {}
        
        # DPO uses dpo_checkpoint_* naming
        if executor_event.get("checkpoint_path"):
            artifacts["checkpoint"] = executor_event["checkpoint_path"]
        if executor_event.get("log_path"):
            artifacts["logs"] = executor_event["log_path"]
        
        return UnifiedEventSchema(
            run_id=run_id,
            event_type=event_type,
            timestamp=executor_event.get("timestamp", datetime.utcnow()),
            phase="training",
            epoch=executor_event.get("epoch"),
            step=executor_event.get("iteration"),  # DPO uses "iteration" not "step"
            metadata={
                **executor_event.get("metadata", {}),
                "original_executor": "dpo",
            },
            artifacts=artifacts,
            metrics=executor_event.get("metrics", {}),
            error_message=executor_event.get("error_message"),
        )
