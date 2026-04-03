import json
from datetime import datetime, timezone

from sqlmodel import Session, select

from trainrail_api.models.decision_log_entry import DecisionLogEntry
from trainrail_api.models.team_workspace import TeamWorkspace
from trainrail_api.schemas.collaboration import (
    TeamWorkspaceCreateRequest,
    TeamWorkspaceMember,
    TeamWorkspaceResponse,
)


_ALLOWED_ROLES = {"viewer", "editor", "approver", "admin"}


def create_team_workspace(
    session: Session,
    payload: TeamWorkspaceCreateRequest,
) -> TeamWorkspaceResponse:
    for member in payload.members:
        if member.role not in _ALLOWED_ROLES:
            raise ValueError(f"Invalid role '{member.role}'")

    workspace = TeamWorkspace(
        org_id=payload.org_id,
        name=payload.name,
        members_json=json.dumps([member.model_dump() for member in payload.members], sort_keys=True),
        updated_at=datetime.now(timezone.utc),
    )
    session.add(workspace)
    session.add(
        DecisionLogEntry(
            entity_type="workspace",
            entity_id=workspace.id,
            action="create",
            actor_role="admin",
            notes=f"Workspace '{workspace.name}' created",
        )
    )
    session.commit()
    session.refresh(workspace)

    return _to_workspace_response(workspace)


def list_team_workspaces(session: Session, org_id: str | None = None) -> list[TeamWorkspaceResponse]:
    query = select(TeamWorkspace).order_by(TeamWorkspace.created_at.desc())
    if org_id:
        query = query.where(TeamWorkspace.org_id == org_id)
    workspaces = list(session.exec(query))
    return [_to_workspace_response(item) for item in workspaces]


def get_team_workspace(session: Session, workspace_id: str) -> TeamWorkspaceResponse | None:
    workspace = session.exec(select(TeamWorkspace).where(TeamWorkspace.id == workspace_id)).first()
    if not workspace:
        return None
    return _to_workspace_response(workspace)


def _to_workspace_response(item: TeamWorkspace) -> TeamWorkspaceResponse:
    members_raw = _decode_members(item.members_json)
    return TeamWorkspaceResponse(
        workspace_id=item.id,
        org_id=item.org_id,
        name=item.name,
        members=members_raw,
        created_at=item.created_at,
    )


def _decode_members(raw: str) -> list[TeamWorkspaceMember]:
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if not isinstance(parsed, list):
        return []

    members: list[TeamWorkspaceMember] = []
    for entry in parsed:
        if not isinstance(entry, dict):
            continue
        try:
            members.append(TeamWorkspaceMember.model_validate(entry))
        except Exception:
            continue
    return members
