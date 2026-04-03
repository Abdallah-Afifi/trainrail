from fastapi import APIRouter, Depends

from trainrail_api.schemas.preflight import PreflightRequest, PreflightResponse
from trainrail_api.security import require_api_key
from trainrail_api.services.preflight_service import run_preflight

router = APIRouter(prefix="/preflight", tags=["preflight"], dependencies=[Depends(require_api_key)])


@router.post("", response_model=PreflightResponse)
def preflight(payload: PreflightRequest) -> PreflightResponse:
    return run_preflight(payload)
