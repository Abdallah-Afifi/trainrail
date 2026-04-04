from datetime import datetime, timezone
from uuid import uuid4

from sqlmodel import Field, SQLModel


class RunEvent(SQLModel, table=True):
    id: str = Field(default_factory=lambda: f"event_{uuid4().hex[:12]}", primary_key=True)
    run_id: str = Field(index=True)
    event_type: str = Field(index=True)
    status: str = Field(index=True)
    message: str
    metadata_json: str = Field(
        default="{}",
        description="JSON metadata for event context. "
        "For provision_complete: {\"environment_id\": str, \"instance_id\": str}. "
        "For training_step: {\"step\": int, \"loss\": float, \"epoch\": int}"
    )
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), index=True)
