from datetime import datetime, timezone
from uuid import uuid4

from sqlmodel import Field, SQLModel


class RunStopLossRecord(SQLModel, table=True):
    id: str = Field(default_factory=lambda: f"rsl_{uuid4().hex[:12]}", primary_key=True)
    run_id: str = Field(index=True)
    stop_reason: str
    threshold_exceeded: str  # budget | duration | manual
    actual_cost_usd: float | None = None
    actual_duration_minutes: float | None = None
    triggered_by: str = Field(default="system")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), index=True)
