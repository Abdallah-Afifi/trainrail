from datetime import datetime, timezone
from uuid import uuid4

from sqlmodel import Field, SQLModel


class RunCostEstimate(SQLModel, table=True):
    id: str = Field(default_factory=lambda: f"rce_{uuid4().hex[:12]}", primary_key=True)
    run_id: str | None = Field(default=None, index=True)
    org_id: str = Field(default="default", index=True)
    model_family: str
    template_type: str
    dataset_size: int
    hardware_tier: str
    estimated_minutes: float
    estimated_cost_usd: float
    confidence: float
    inputs_snapshot_json: str = Field(default="{}")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), index=True)
