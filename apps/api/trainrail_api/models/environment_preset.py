from datetime import datetime, timezone
from uuid import uuid4

from sqlmodel import Field, SQLModel


class EnvironmentPreset(SQLModel, table=True):
    """
    Hardware-tier based environment presets for common training scenarios.
    Maps (hardware_tier, framework_variant) → template with predefined configurations.
    """
    
    id: str = Field(default_factory=lambda: f"emp_{uuid4().hex[:12]}", primary_key=True)
    name: str = Field(index=True)  # e.g., "tier-1-dev-pytorch", "tier-2-gpu-cuda12"
    description: str
    hardware_tier: str = Field(index=True)  # DEVELOPMENT, TESTING, PRODUCTION
    
    # Framework configuration
    framework: str  # e.g., "pytorch"
    framework_version: str  # e.g., "2.2"
    cuda_version: str  # e.g., "12.1" or "cpu"
    python_version: str  # e.g., "3.11"
    
    # Hardware constraints
    min_cpu_count: int = 2  # Minimum CPU cores required
    recommended_cpu_count: int = 4  # Recommended CPU cores
    min_ram_gb: int  # Minimum RAM required
    recommended_ram_gb: int  # Recommended RAM
    min_vram_gb: int | None = None  # GPU VRAM (None for CPU-only)
    recommended_vram_gb: int | None = None
    num_gpus: int = 0  # Number of GPUs
    supports_distributed: bool = False  # Can run with distributed training
    
    # Package constraints as JSON (major packages and constraints)
    # e.g., {"transformers": ">=4.30,<5.0", "huggingface-hub": ">=0.16"}
    package_constraints_json: str = Field(
        default="{}",
        description="JSON object mapping package names to version constraints. "
        'Format: {"package_name": "version_spec", ...}'
    )
    
    # Compatible executors and templates
    # e.g., ["local", "container"] or ["container", "distributed"]
    compatible_executors_json: str = Field(
        default="[]",
        description="JSON array of compatible executor backends. "
        'Values: ["local", "container", "distributed", "synthetic"]'
    )
    # e.g., ["sft", "dpo"] or ["sft"]
    compatible_templates_json: str = Field(
        default="[]",
        description="JSON array of compatible training template types. "
        'Values: ["sft", "dpo", "preference_optimization"]'
    )
    
    # Metadata
    is_active: bool = Field(default=True, index=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), index=True)
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
