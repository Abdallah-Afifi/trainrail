from datetime import datetime, timezone
from uuid import uuid4

from sqlmodel import Field, SQLModel


class DecisionLogEntry(SQLModel, table=True):
    id: str = Field(default_factory=lambda: f"dlog_{uuid4().hex[:12]}", primary_key=True)
    entity_type: str = Field(index=True)  # run | template | environment
    entity_id: str = Field(index=True)
    action: str = Field(index=True)  # approve | reject | annotate | promote | deprecate | stop_loss
    actor_role: str = Field(default="system", index=True)
    notes: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), index=True)
