from datetime import datetime, timezone
from uuid import uuid4

from sqlmodel import Field, SQLModel


class Run(SQLModel, table=True):
    id: str = Field(default_factory=lambda: f"run_{uuid4().hex[:12]}", primary_key=True)
    model_name: str
    dataset_uri: str
    compute_target: str
    trainer: str
    config_json: str
    status: str = Field(default="queued", index=True)
    failure_category: str | None = None
    suggested_fix: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), index=True)
