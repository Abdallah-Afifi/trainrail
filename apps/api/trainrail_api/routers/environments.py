from typing import Literal
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlmodel import Session

from trainrail_api.db import get_session
from trainrail_api.schemas.environments import (
    EnvironmentProfileCreateRequest,
    EnvironmentProfileResponse,
    EnvironmentProfileVersionCreateRequest,
    EnvironmentProfileVersionResponse,
    EnvironmentValidationRecordListResponse,
    EnvironmentValidationRecordResponse,
    EnvironmentValidationRequest,
    EnvironmentValidationResponse,
)
from trainrail_api.security import require_api_key
from trainrail_api.services.environment_service import (
    create_environment_profile,
    create_environment_profile_version,
    get_environment_profile_version,
    list_environment_validation_records,
    list_environment_profile_versions,
    list_environment_profiles,
    validate_environment_profile_version,
)

router = APIRouter(prefix="/environments", tags=["environments"], dependencies=[Depends(require_api_key)])


@router.post("/profiles", response_model=EnvironmentProfileResponse)
def create_environment_profile_endpoint(
    payload: EnvironmentProfileCreateRequest,
    session: Session = Depends(get_session),
) -> EnvironmentProfileResponse:
    return create_environment_profile(session, payload)


@router.get("/profiles", response_model=list[EnvironmentProfileResponse])
def list_environment_profiles_endpoint(
    session: Session = Depends(get_session),
) -> list[EnvironmentProfileResponse]:
    return list_environment_profiles(session)


@router.post("/profiles/{profile_id}/versions", response_model=EnvironmentProfileVersionResponse)
def create_environment_profile_version_endpoint(
    profile_id: str,
    payload: EnvironmentProfileVersionCreateRequest,
    session: Session = Depends(get_session),
) -> EnvironmentProfileVersionResponse:
    version = create_environment_profile_version(session, profile_id, payload)
    if not version:
        raise HTTPException(status_code=404, detail="Environment profile not found")
    return version


@router.get("/profiles/{profile_id}/versions", response_model=list[EnvironmentProfileVersionResponse])
def list_environment_profile_versions_endpoint(
    profile_id: str,
    session: Session = Depends(get_session),
) -> list[EnvironmentProfileVersionResponse]:
    return list_environment_profile_versions(session, profile_id)


@router.get("/versions/{version_id}", response_model=EnvironmentProfileVersionResponse)
def get_environment_profile_version_endpoint(
    version_id: str,
    session: Session = Depends(get_session),
) -> EnvironmentProfileVersionResponse:
    version = get_environment_profile_version(session, version_id)
    if not version:
        raise HTTPException(status_code=404, detail="Environment profile version not found")
    return version


@router.post("/versions/{version_id}/validate", response_model=EnvironmentValidationResponse)
def validate_environment_profile_version_endpoint(
    version_id: str,
    payload: EnvironmentValidationRequest,
    session: Session = Depends(get_session),
) -> EnvironmentValidationResponse:
    result = validate_environment_profile_version(session, version_id, payload)
    if not result:
        raise HTTPException(status_code=404, detail="Environment profile version not found")
    return result


@router.get(
    "/versions/{version_id}/validations",
    response_model=EnvironmentValidationRecordListResponse,
)
def list_environment_validation_records_endpoint(
    version_id: str,
    result: Literal["pass", "fail"] | None = Query(default=None),
    sort: Literal["asc", "desc"] = Query(default="desc"),
    limit: int | None = Query(default=None, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    since: datetime | None = Query(default=None),
    until: datetime | None = Query(default=None),
    session: Session = Depends(get_session),
) -> EnvironmentValidationRecordListResponse:
    records = list_environment_validation_records(
        session,
        version_id,
        result=result,
        sort=sort,
        limit=limit,
        offset=offset,
        since=since,
        until=until,
    )
    if records is None:
        raise HTTPException(status_code=404, detail="Environment profile version not found")
    return records
