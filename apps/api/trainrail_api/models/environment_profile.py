from datetime import datetime, timezone
from uuid import uuid4

from sqlmodel import Field, SQLModel


class EnvironmentProfile(SQLModel, table=True):
    id: str = Field(default_factory=lambda: f"ep_{uuid4().hex[:12]}", primary_key=True)
    name: str = Field(index=True)
    description: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), index=True)
