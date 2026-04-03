from fastapi import APIRouter, Depends, Query
from sqlmodel import Session, select
from datetime import datetime, timedelta
from typing import List, Optional
import logging

from trainrail_api.db import get_session
from trainrail_api.security import require_api_key
from trainrail_api.services.metrics_service import get_metrics
from trainrail_api.services.metrics_scheduler import MetricsScheduler
from trainrail_api.models import MetricsSnapshot, WindowType

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/metrics", tags=["metrics"], dependencies=[Depends(require_api_key)])


@router.get("")
def get_metrics_endpoint(days: int | None = None, session: Session = Depends(get_session)) -> dict:
    return get_metrics(session, days=days)


@router.get("/snapshots")
def list_metrics_snapshots(
    session: Session = Depends(get_session),
    window_type: Optional[WindowType] = None,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> List[MetricsSnapshot]:
    """List historical metrics snapshots.
    
    GET /metrics/snapshots?window_type=measurement&limit=50
    """
    query = select(MetricsSnapshot)
    
    if window_type:
        query = query.where(MetricsSnapshot.window_type == window_type)
    
    query = (
        query.order_by(MetricsSnapshot.snapshot_datetime.desc())
        .limit(limit)
        .offset(offset)
    )
    return session.exec(query).all()


@router.post("/snapshots/create")
def create_snapshot_manual(
    window_days: int = Query(7, ge=1, le=90),
    window_type: WindowType = Query(WindowType.MEASUREMENT),
    session: Session = Depends(get_session),
) -> MetricsSnapshot:
    """Manually trigger snapshot creation.
    
    POST /metrics/snapshots/create?window_days=7&window_type=measurement
    """
    scheduler = MetricsScheduler(session)
    
    end_time = datetime.utcnow()
    start_time = end_time - timedelta(days=window_days)
    
    return scheduler.create_snapshot(start_time, end_time, window_type)


@router.post("/snapshots/baseline")
def create_baseline_snapshot(
    window_days: int = Query(7, ge=1, le=14),
    session: Session = Depends(get_session),
) -> MetricsSnapshot:
    """Create a baseline snapshot before measurement phase.
    
    POST /metrics/snapshots/baseline?window_days=7
    """
    scheduler = MetricsScheduler(session)
    return scheduler.create_baseline_snapshot(window_days)


@router.get("/snapshots/latest")
def get_latest_snapshot(
    session: Session = Depends(get_session),
) -> Optional[MetricsSnapshot]:
    """Get the most recent metrics snapshot.
    
    GET /metrics/snapshots/latest
    """
    query = select(MetricsSnapshot).order_by(
        MetricsSnapshot.snapshot_datetime.desc()
    ).limit(1)
    return session.exec(query).first()
