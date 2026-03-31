from collections.abc import Generator
import json
import os

from sqlmodel import Session, SQLModel, create_engine, select

from trainrail_api import models  # noqa: F401

DATABASE_URL = os.getenv("TRAINRAIL_DATABASE_URL", "sqlite:///./trainrail.db")

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, echo=False, connect_args=connect_args)


def init_db() -> None:
    """Initialize database schema and seed default environment presets."""
    SQLModel.metadata.create_all(engine)
    _bootstrap_default_presets()


def _bootstrap_default_presets() -> None:
    """Seed standard environment presets if they don't exist."""
    try:
        from trainrail_api.models.environment_preset import EnvironmentPreset
        
        with Session(engine) as session:
            # Check if presets already exist
            existing = session.exec(select(EnvironmentPreset)).first()
            if existing:
                return  # Already seeded
            
            presets = [
                EnvironmentPreset(
                    name="tier-1-dev-cpu",
                    description="Local development environment (CPU only)",
                    hardware_tier="DEVELOPMENT",
                    framework="pytorch",
                    framework_version="2.2",
                    cuda_version="cpu",
                    python_version="3.11",
                    min_ram_gb=2,
                    recommended_ram_gb=4,
                    min_vram_gb=None,
                    recommended_vram_gb=None,
                    num_gpus=0,
                    supports_distributed=False,
                    package_constraints_json=json.dumps({
                        "torch": ">=2.2,<2.3",
                        "transformers": ">=4.30"
                    }),
                    compatible_executors_json=json.dumps(["local"]),
                    compatible_templates_json=json.dumps(["sft"]),
                    is_active=True,
                ),
                EnvironmentPreset(
                    name="tier-2-test-gpu-single",
                    description="Single GPU testing environment (8-24GB VRAM)",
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
                        "transformers": ">=4.30",
                        "accelerate": ">=0.29"
                    }),
                    compatible_executors_json=json.dumps(["container", "local"]),
                    compatible_templates_json=json.dumps(["sft", "dpo"]),
                    is_active=True,
                ),
                EnvironmentPreset(
                    name="tier-2-test-gpu-multi",
                    description="Multi-GPU testing (2x GPU, 16-48GB VRAM each)",
                    hardware_tier="TESTING",
                    framework="pytorch",
                    framework_version="2.2",
                    cuda_version="12.1",
                    python_version="3.11",
                    min_ram_gb=8,
                    recommended_ram_gb=16,
                    min_vram_gb=16,
                    recommended_vram_gb=48,
                    num_gpus=2,
                    supports_distributed=True,
                    package_constraints_json=json.dumps({
                        "torch": ">=2.2,<2.3",
                        "transformers": ">=4.30",
                        "accelerate": ">=0.29"
                    }),
                    compatible_executors_json=json.dumps(["container", "distributed"]),
                    compatible_templates_json=json.dumps(["sft", "dpo", "preference_optimization"]),
                    is_active=True,
                ),
                EnvironmentPreset(
                    name="tier-3-prod-gpu-high-memory",
                    description="Production GPU tier (4x GPU or H100, 80GB+ VRAM)",
                    hardware_tier="PRODUCTION",
                    framework="pytorch",
                    framework_version="2.2",
                    cuda_version="12.1",
                    python_version="3.11",
                    min_ram_gb=16,
                    recommended_ram_gb=32,
                    min_vram_gb=40,
                    recommended_vram_gb=80,
                    num_gpus=4,
                    supports_distributed=True,
                    package_constraints_json=json.dumps({
                        "torch": ">=2.2,<2.3",
                        "transformers": ">=4.30",
                        "accelerate": ">=0.29",
                        "flash-attn": ">=2.0"
                    }),
                    compatible_executors_json=json.dumps(["container", "distributed"]),
                    compatible_templates_json=json.dumps(["sft", "dpo", "preference_optimization"]),
                    is_active=True,
                ),
                EnvironmentPreset(
                    name="tier-4-cluster-distributed",
                    description="Cluster environment (distributed training across nodes)",
                    hardware_tier="PRODUCTION",
                    framework="pytorch",
                    framework_version="2.2",
                    cuda_version="12.1",
                    python_version="3.11",
                    min_ram_gb=32,
                    recommended_ram_gb=64,
                    min_vram_gb=80,
                    recommended_vram_gb=80,
                    num_gpus=8,
                    supports_distributed=True,
                    package_constraints_json=json.dumps({
                        "torch": ">=2.2,<2.3",
                        "transformers": ">=4.30",
                        "accelerate": ">=0.29",
                        "torch-distributed-debug": ">=1.0"
                    }),
                    compatible_executors_json=json.dumps(["distributed"]),
                    compatible_templates_json=json.dumps(["sft", "dpo", "preference_optimization"]),
                    is_active=True,
                ),
            ]
            
            session.add_all(presets)
            session.commit()
    except Exception as e:
        # Bootstrap failed but continue - hardcoded defaults will be used in recommendations
        print(f"[warning] Preset bootstrap failed: {e}. Using hardcoded recommendations instead.")
        pass


def get_session() -> Generator[Session, None, None]:
    with Session(engine) as session:
        yield session
