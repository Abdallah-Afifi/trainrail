from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session

from trainrail_api.db import get_session
from trainrail_api.schemas.datasets import (
    DatasetCreateRequest,
    DatasetReadinessResponse,
    DatasetQualityReportCreateRequest,
    DatasetQualityReportResponse,
    DatasetResponse,
    DatasetVersionCreateRequest,
    DatasetVersionResponse,
)
from trainrail_api.security import require_api_key
from trainrail_api.services.dataset_service import (
    create_dataset,
    create_dataset_version,
    create_quality_report,
    get_dataset_readiness,
    get_dataset_version,
    get_latest_quality_report,
    list_datasets,
    list_dataset_versions,
)

router = APIRouter(prefix="/datasets", tags=["datasets"], dependencies=[Depends(require_api_key)])


@router.post("", response_model=DatasetResponse)
def create_dataset_endpoint(
    payload: DatasetCreateRequest,
    session: Session = Depends(get_session),
) -> DatasetResponse:
    return create_dataset(session, payload)


@router.get("", response_model=list[DatasetResponse])
def list_datasets_endpoint(session: Session = Depends(get_session)) -> list[DatasetResponse]:
    return list_datasets(session)


@router.post("/{dataset_id}/versions", response_model=DatasetVersionResponse)
def create_dataset_version_endpoint(
    dataset_id: str,
    payload: DatasetVersionCreateRequest,
    session: Session = Depends(get_session),
) -> DatasetVersionResponse:
    version = create_dataset_version(session, dataset_id, payload)
    if not version:
        raise HTTPException(status_code=404, detail="Dataset not found")
    return version


@router.get("/{dataset_id}/versions", response_model=list[DatasetVersionResponse])
def list_dataset_versions_endpoint(
    dataset_id: str,
    session: Session = Depends(get_session),
) -> list[DatasetVersionResponse]:
    return list_dataset_versions(session, dataset_id)


@router.get("/versions/{version_id}", response_model=DatasetVersionResponse)
def get_dataset_version_endpoint(
    version_id: str,
    session: Session = Depends(get_session),
) -> DatasetVersionResponse:
    version = get_dataset_version(session, version_id)
    if not version:
        raise HTTPException(status_code=404, detail="Dataset version not found")
    return version


@router.post("/versions/{version_id}/quality-report", response_model=DatasetQualityReportResponse)
def create_quality_report_endpoint(
    version_id: str,
    payload: DatasetQualityReportCreateRequest,
    session: Session = Depends(get_session),
) -> DatasetQualityReportResponse:
    report = create_quality_report(session, version_id, payload)
    if not report:
        raise HTTPException(status_code=404, detail="Dataset version not found")
    return report


@router.get("/versions/{version_id}/quality-report", response_model=DatasetQualityReportResponse)
def get_quality_report_endpoint(
    version_id: str,
    session: Session = Depends(get_session),
) -> DatasetQualityReportResponse:
    report = get_latest_quality_report(session, version_id)
    if not report:
        raise HTTPException(status_code=404, detail="Quality report not found")
    return report


@router.get("/versions/{version_id}/readiness", response_model=DatasetReadinessResponse)
def get_dataset_readiness_endpoint(
    version_id: str,
    session: Session = Depends(get_session),
) -> DatasetReadinessResponse:
    readiness = get_dataset_readiness(session, version_id)
    if not readiness:
        raise HTTPException(status_code=404, detail="Dataset readiness not found")
    return readiness
