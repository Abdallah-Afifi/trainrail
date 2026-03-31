from fastapi import APIRouter, Depends
from sqlmodel import Session

from trainrail_api.db import get_session
from trainrail_api.security import require_api_key
from trainrail_api.services.metrics_service import get_metrics

router = APIRouter(prefix="/metrics", tags=["metrics"], dependencies=[Depends(require_api_key)])


@router.get("")
def get_metrics_endpoint(days: int | None = None, session: Session = Depends(get_session)) -> dict:
    return get_metrics(session, days=days)
