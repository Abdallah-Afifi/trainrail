from fastapi import APIRouter

from trainrail_api.schemas.preflight import PreflightRequest, PreflightResponse
from trainrail_api.services.preflight_service import run_preflight

router = APIRouter(prefix="/preflight", tags=["preflight"])


@router.post("", response_model=PreflightResponse)
def preflight(payload: PreflightRequest) -> PreflightResponse:
    return run_preflight(payload)
