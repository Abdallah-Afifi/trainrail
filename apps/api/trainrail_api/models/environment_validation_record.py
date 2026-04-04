from datetime import datetime, timezone
from uuid import uuid4

from sqlmodel import Field, SQLModel


class EnvironmentValidationRecord(SQLModel, table=True):
    id: str = Field(default_factory=lambda: f"evr_{uuid4().hex[:12]}", primary_key=True)
    environment_profile_version_id: str = Field(index=True)
    result: str = Field(index=True)
    score: int
    checks_json: str = Field(
        default="[]",
        description="JSON array of validation checks performed. "
        'Format: [{"check_name": str, "status": "pass"|"warn"|"fail", "details": str}, ...]'
    )
    remediation_json: str = Field(
        default="[]",
        description="JSON array of remediation steps for failed checks. "
        'Format: [{"check_name": str, "remediation": str, "priority": "high"|"medium"|"low"}, ...]'
    )
    validated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), index=True)
