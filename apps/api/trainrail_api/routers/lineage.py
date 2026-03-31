from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session

from trainrail_api.db import get_session
from trainrail_api.security import require_api_key
from trainrail_api.services.lineage_service import get_lineage

router = APIRouter(prefix="/lineage", tags=["lineage"], dependencies=[Depends(require_api_key)])


@router.get("/{run_id}")
def get_lineage_endpoint(run_id: str, session: Session = Depends(get_session)) -> dict:
    lineage = get_lineage(session, run_id)
    if not lineage:
        raise HTTPException(status_code=404, detail="Run not found")
    return lineage
