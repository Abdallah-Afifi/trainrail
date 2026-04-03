from datetime import datetime, timezone
from uuid import uuid4

from sqlmodel import Field, SQLModel


class EnvironmentProfileVersion(SQLModel, table=True):
    id: str = Field(default_factory=lambda: f"epv_{uuid4().hex[:12]}", primary_key=True)
    profile_id: str = Field(index=True)
    version_label: str
    framework: str
    cuda_version: str
    python_version: str
    toolchain_json: str = Field(
        default="{}",
        description="JSON containing installed packages and versions. "
        'Format: {"installed_packages": [{"name": str, "version": str}, ...], '
        '"environment_variables": {"VAR": str, ...}}'
    )
    content_hash: str = Field(index=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), index=True)
