from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import Column, Text
from sqlmodel import Field, SQLModel


class DatasetVersion(SQLModel, table=True):
    __tablename__ = "dataset_version"

    id: str = Field(default_factory=lambda: f"dsv_{uuid4().hex[:12]}", primary_key=True)
    dataset_id: str = Field(index=True)
    source_uri: str
    schema_definition_json: str = Field(
        sa_column=Column("schema_json", Text, nullable=False),
        description="JSON schema describing the dataset structure. "
        'Expected: {"columns": [{"name": str, "type": str, "nullable": bool}, ...]}'
    )
    row_count: int
    content_hash: str = Field(index=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), index=True)
