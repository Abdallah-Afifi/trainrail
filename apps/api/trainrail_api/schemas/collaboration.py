from datetime import datetime

from pydantic import BaseModel, Field


class TeamWorkspaceMember(BaseModel):
    user_id: str
    role: str = Field(..., examples=["viewer", "editor", "approver", "admin"])


class TeamWorkspaceCreateRequest(BaseModel):
    org_id: str = Field(default="default")
    name: str
    members: list[TeamWorkspaceMember] = Field(default_factory=list)


class TeamWorkspaceResponse(BaseModel):
    workspace_id: str
    org_id: str
    name: str
    members: list[TeamWorkspaceMember] = Field(default_factory=list)
    created_at: datetime
