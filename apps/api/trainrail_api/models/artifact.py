from datetime import datetime, timezone
from uuid import uuid4

from sqlmodel import Field, SQLModel


class Artifact(SQLModel, table=True):
    id: str = Field(default_factory=lambda: f"artifact_{uuid4().hex[:12]}", primary_key=True)
    run_id: str = Field(index=True)
    kind: str = Field(index=True)
    uri: str
    metadata_json: str = Field(
        default="{}",
        description="JSON metadata specific to artifact type. "
        "For model: {\"model_id\": str, \"checkpoint\": int, \"loss\": float}. "
        "For metrics: {\"name\": str, \"value\": float, \"step\": int}"
    )
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), index=True)
