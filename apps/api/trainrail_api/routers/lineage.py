from fastapi import APIRouter, HTTPException

from trainrail_api.services.lineage_service import get_lineage

router = APIRouter(prefix="/lineage", tags=["lineage"])


@router.get("/{run_id}")
def get_lineage_endpoint(run_id: str) -> dict:
    lineage = get_lineage(run_id)
    if not lineage:
        raise HTTPException(status_code=404, detail="Run not found")
    return lineage
