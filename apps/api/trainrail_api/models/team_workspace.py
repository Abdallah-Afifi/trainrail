from datetime import datetime, timezone
from uuid import uuid4

from sqlmodel import Field, SQLModel


class TeamWorkspace(SQLModel, table=True):
    id: str = Field(default_factory=lambda: f"ws_{uuid4().hex[:12]}", primary_key=True)
    org_id: str = Field(index=True)
    name: str = Field(index=True)
    members_json: str = Field(default="[]")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), index=True)
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
