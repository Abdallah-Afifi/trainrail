from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import CheckConstraint
from sqlmodel import Field, SQLModel


class EnvironmentProfile(SQLModel, table=True):
    __table_args__ = (
        CheckConstraint(
            "promotion_state IN ('draft','approved','deprecated')",
            name="ck_environment_profile_promotion_state",
        ),
    )

    id: str = Field(default_factory=lambda: f"ep_{uuid4().hex[:12]}", primary_key=True)
    name: str = Field(index=True)
    description: str
    promotion_state: str = Field(default="draft", index=True)  # draft | approved | deprecated
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), index=True)
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
