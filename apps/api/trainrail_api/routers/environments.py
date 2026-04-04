from typing import Literal
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlmodel import Session

from trainrail_api.db import get_session
from trainrail_api.schemas.environments import (
    EnvironmentPromotionUpdateRequest,
    EnvironmentProfileCreateRequest,
    EnvironmentProfileResponse,
    EnvironmentProfileVersionCreateRequest,
    EnvironmentProfileVersionResponse,
    EnvironmentValidationRecordListResponse,
    EnvironmentValidationRecordResponse,
    EnvironmentValidationSummaryResponse,
    EnvironmentValidationRequest,
    EnvironmentValidationResponse,
    EnvironmentRecommendationRequest,
    EnvironmentRecommendationResponse,
    ProfileDriftAnalysisResponse,
)
from trainrail_api.security import require_api_key
from trainrail_api.services.environment_service import (
    create_environment_profile,
    create_environment_profile_version,
    get_environment_validation_summary,
    get_environment_profile_version,
    list_environment_validation_records,
    list_environment_profile_versions,
    list_environment_profiles,
    update_environment_profile_promotion_state,
    validate_environment_profile_version,
)
from trainrail_api.services.environment_recommender import (
    recommend_environment,
    analyze_profile_drift,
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


@router.get(
    "/versions/{version_id}/validation-summary",
    response_model=EnvironmentValidationSummaryResponse,
)
def get_environment_validation_summary_endpoint(
    version_id: str,
    session: Session = Depends(get_session),
) -> EnvironmentValidationSummaryResponse:
    summary = get_environment_validation_summary(session, version_id)
    if summary is None:
        raise HTTPException(status_code=404, detail="Environment profile version not found")
    return summary


@router.post(
    "/recommend",
    response_model=EnvironmentRecommendationResponse,
)
def recommend_environment_endpoint(
    payload: EnvironmentRecommendationRequest,
    session: Session = Depends(get_session),
) -> EnvironmentRecommendationResponse:
    """
    Recommend environment presets based on training requirements.
    
    Analyzes model family, recipe type, dataset size, and training strategy 
    to suggest optimal hardware configurations.
    
    Returns ranked list of preset recommendations (best first) with:
    - Hardware tier (development, testing, production)
    - VRAM and CPU requirements
    - Compatibility flags
    - Reasoning for recommendation
    """
    recommendation = recommend_environment(session, payload)
    
    if recommendation is None:
        raise HTTPException(status_code=500, detail="Failed to generate recommendation")
    
    return recommendation


@router.get(
    "/profiles/{profile_id}/drift-analysis",
    response_model=ProfileDriftAnalysisResponse,
)
def analyze_profile_drift_endpoint(
    profile_id: str,
    session: Session = Depends(get_session),
) -> ProfileDriftAnalysisResponse:
    """
    Analyze profile drift by comparing validation success rates over time.
    
    Detects when validation pass rate drops suddenly (indicating environment drift/degradation).
    Returns:
    - Current success rate from last 7 days
    - Previous success rate for comparison
    - Likely cause if drift detected
    - Remediation steps
    
    Drift confidence is 0.0-1.0:
    - < 0.5: Low confidence, likely random variation
    - 0.5-0.8: Medium confidence, probable drift
    - > 0.8: High confidence, clear drift pattern
    """
    analysis = analyze_profile_drift(session, profile_id)
    
    if analysis is None:
        raise HTTPException(
            status_code=404,
            detail=f"Environment profile {profile_id} not found or has no versions"
        )
    
    return analysis


@router.post("/profiles/{profile_id}/promotion-state", response_model=EnvironmentProfileResponse)
def update_profile_promotion_state_endpoint(
    profile_id: str,
    payload: EnvironmentPromotionUpdateRequest,
    session: Session = Depends(get_session),
) -> EnvironmentProfileResponse:
    profile = update_environment_profile_promotion_state(
        session,
        profile_id,
        payload.state,
        payload.actor_role,
        payload.notes,
    )
    if not profile:
        raise HTTPException(status_code=404, detail="Environment profile not found")
    return profile
