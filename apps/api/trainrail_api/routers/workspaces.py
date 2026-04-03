from fastapi import APIRouter, Depends, HTTPException, Query
from sqlmodel import Session

from trainrail_api.db import get_session
from trainrail_api.schemas.collaboration import TeamWorkspaceCreateRequest, TeamWorkspaceResponse
from trainrail_api.security import require_api_key
from trainrail_api.services.collaboration_service import (
    create_team_workspace,
    get_team_workspace,
    list_team_workspaces,
)

router = APIRouter(prefix="/workspaces", tags=["workspaces"], dependencies=[Depends(require_api_key)])


@router.post("", response_model=TeamWorkspaceResponse)
def create_team_workspace_endpoint(
    payload: TeamWorkspaceCreateRequest,
    session: Session = Depends(get_session),
) -> TeamWorkspaceResponse:
    try:
        return create_team_workspace(session, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("", response_model=list[TeamWorkspaceResponse])
def list_team_workspaces_endpoint(
    org_id: str | None = Query(default=None),
    session: Session = Depends(get_session),
) -> list[TeamWorkspaceResponse]:
    return list_team_workspaces(session, org_id=org_id)


@router.get("/{workspace_id}", response_model=TeamWorkspaceResponse)
def get_team_workspace_endpoint(
    workspace_id: str,
    session: Session = Depends(get_session),
) -> TeamWorkspaceResponse:
    workspace = get_team_workspace(session, workspace_id)
    if not workspace:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return workspace
