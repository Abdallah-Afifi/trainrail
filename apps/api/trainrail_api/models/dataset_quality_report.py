from datetime import datetime, timezone
from uuid import uuid4

from sqlmodel import Field, SQLModel


class DatasetQualityReport(SQLModel, table=True):
    id: str = Field(default_factory=lambda: f"dq_{uuid4().hex[:12]}", primary_key=True)
    dataset_version_id: str = Field(index=True)
    null_rate: float
    schema_mismatch_count: int
    duplicate_rate: float
    quality_score: int
    summary_json: str = Field(
        default="{}",
        description="JSON summary of quality issues. "
        'Format: {"issues": [{"column": str, "issue_type": str, "count": int}, ...], '
        '"recommendations": [str, ...]}'
    )
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), index=True)
