from datetime import datetime, timezone
from uuid import uuid4

from sqlmodel import Field, SQLModel


class RunBudgetPolicy(SQLModel, table=True):
    id: str = Field(default_factory=lambda: f"rbp_{uuid4().hex[:12]}", primary_key=True)
    org_id: str = Field(index=True)
    max_cost_usd: float | None = None
    max_duration_minutes: int | None = None
    enforcement_mode: str = Field(default="warn", index=True)  # warn | block
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), index=True)
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
