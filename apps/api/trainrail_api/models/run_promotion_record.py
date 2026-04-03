from datetime import datetime, timezone
from uuid import uuid4

from sqlmodel import Field, SQLModel


class RunPromotionRecord(SQLModel, table=True):
    id: str = Field(default_factory=lambda: f"promo_{uuid4().hex[:12]}", primary_key=True)
    run_id: str = Field(index=True)
    decision: str = Field(index=True)  # promoted | blocked
    reason: str
    scores_json: str = Field(default="{}")
    thresholds_json: str = Field(default="{}")
    failed_checks_json: str = Field(default="[]")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), index=True)
