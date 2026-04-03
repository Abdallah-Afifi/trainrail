from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import CheckConstraint, UniqueConstraint
from sqlmodel import Field, SQLModel


class TrainingTemplate(SQLModel, table=True):
    __table_args__ = (
        UniqueConstraint("name", "template_type", name="uq_template_name_type"),
        CheckConstraint(
            "promotion_state IN ('draft','approved','deprecated')",
            name="ck_training_template_promotion_state",
        ),
    )

    id: str = Field(default_factory=lambda: f"tmpl_{uuid4().hex[:12]}", primary_key=True)
    name: str = Field(index=True)
    template_type: str = Field(index=True)
    promotion_state: str = Field(default="draft", index=True)  # draft | approved | deprecated
    spec_json: str = Field(
        default="{}",
        description="JSON template specification with training parameters. "
        'Format: {"required_config": [str, ...], "default_config": {str: any}, '
        '"constraints": {str: str}, "compatible_executors": [str, ...]}'
    )
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), index=True)
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
