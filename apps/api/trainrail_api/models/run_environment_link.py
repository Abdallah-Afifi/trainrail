from datetime import datetime, timezone

from sqlmodel import Field, SQLModel


class RunEnvironmentLink(SQLModel, table=True):
    run_id: str = Field(primary_key=True)
    environment_profile_version_id: str = Field(index=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), index=True)
