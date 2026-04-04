from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import CheckConstraint
from sqlmodel import Field, SQLModel


class RunApprovalGate(SQLModel, table=True):
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','approved','rejected')",
            name="ck_run_approval_gate_status",
        ),
    )

    id: str = Field(default_factory=lambda: f"rag_{uuid4().hex[:12]}", primary_key=True)
    run_id: str = Field(index=True)
    required_roles_json: str = Field(default='["approver"]')
    status: str = Field(default="pending", index=True)  # pending | approved | rejected
    decision_comment: str | None = None
    decided_by_role: str | None = None
    decided_at: datetime | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc), index=True)
