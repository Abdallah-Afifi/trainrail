from datetime import datetime, timezone
from uuid import uuid4

from sqlmodel import Field, SQLModel


class RunAnnotation(SQLModel, table=True):
    id: str = Field(default_factory=lambda: f"anno_{uuid4().hex[:12]}", primary_key=True)
    run_id: str = Field(index=True)
    message: str
    author_role: str = Field(default="viewer", index=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), index=True)
