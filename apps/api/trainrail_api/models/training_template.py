from datetime import datetime, timezone
from uuid import uuid4

from sqlmodel import Field, SQLModel


class TrainingTemplate(SQLModel, table=True):
    id: str = Field(default_factory=lambda: f"tmpl_{uuid4().hex[:12]}", primary_key=True)
    name: str = Field(index=True)
    template_type: str = Field(index=True)
    spec_json: str = Field(default="{}")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), index=True)
