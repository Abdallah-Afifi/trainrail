import json
from hashlib import sha256

from sqlmodel import Session, select

from trainrail_api.models.dataset import Dataset
from trainrail_api.models.dataset_quality_report import DatasetQualityReport
from trainrail_api.models.dataset_version import DatasetVersion
from trainrail_api.schemas.datasets import (
    DatasetCreateRequest,
    DatasetQualityReportCreateRequest,
    DatasetQualityReportResponse,
    DatasetResponse,
    DatasetVersionCreateRequest,
    DatasetVersionResponse,
)


def create_dataset(session: Session, payload: DatasetCreateRequest) -> DatasetResponse:
    dataset = Dataset(name=payload.name, description=payload.description)
    session.add(dataset)
    session.commit()
    session.refresh(dataset)
    return DatasetResponse(
        dataset_id=dataset.id,
        name=dataset.name,
        description=dataset.description,
        created_at=dataset.created_at,
    )


def list_datasets(session: Session) -> list[DatasetResponse]:
    datasets = list(session.exec(select(Dataset).order_by(Dataset.created_at.desc())))
    return [
        DatasetResponse(
            dataset_id=item.id,
            name=item.name,
            description=item.description,
            created_at=item.created_at,
        )
        for item in datasets
    ]


def create_dataset_version(
    session: Session,
    dataset_id: str,
    payload: DatasetVersionCreateRequest,
) -> DatasetVersionResponse | None:
    dataset = session.exec(select(Dataset).where(Dataset.id == dataset_id)).first()
    if not dataset:
        return None

    schema_definition_json = json.dumps(payload.schema_definition, sort_keys=True)
    content_hash = sha256(
        f"{dataset_id}|{payload.source_uri}|{schema_definition_json}|{payload.row_count}".encode("utf-8")
    ).hexdigest()[:16]

    version = DatasetVersion(
        dataset_id=dataset_id,
        source_uri=payload.source_uri,
        schema_definition_json=schema_definition_json,
        row_count=payload.row_count,
        content_hash=content_hash,
    )
    session.add(version)
    session.commit()
    session.refresh(version)

    return DatasetVersionResponse(
        dataset_version_id=version.id,
        dataset_id=version.dataset_id,
        source_uri=version.source_uri,
        row_count=version.row_count,
        content_hash=version.content_hash,
        created_at=version.created_at,
    )


def list_dataset_versions(session: Session, dataset_id: str) -> list[DatasetVersionResponse]:
    versions = list(
        session.exec(
            select(DatasetVersion)
            .where(DatasetVersion.dataset_id == dataset_id)
            .order_by(DatasetVersion.created_at.desc())
        )
    )
    return [
        DatasetVersionResponse(
            dataset_version_id=item.id,
            dataset_id=item.dataset_id,
            source_uri=item.source_uri,
            row_count=item.row_count,
            content_hash=item.content_hash,
            created_at=item.created_at,
        )
        for item in versions
    ]


def get_dataset_version(session: Session, version_id: str) -> DatasetVersionResponse | None:
    version = session.exec(select(DatasetVersion).where(DatasetVersion.id == version_id)).first()
    if not version:
        return None
    return DatasetVersionResponse(
        dataset_version_id=version.id,
        dataset_id=version.dataset_id,
        source_uri=version.source_uri,
        row_count=version.row_count,
        content_hash=version.content_hash,
        created_at=version.created_at,
    )


def create_quality_report(
    session: Session,
    version_id: str,
    payload: DatasetQualityReportCreateRequest,
) -> DatasetQualityReportResponse | None:
    version = session.exec(select(DatasetVersion).where(DatasetVersion.id == version_id)).first()
    if not version:
        return None

    report = DatasetQualityReport(
        dataset_version_id=version_id,
        null_rate=payload.null_rate,
        schema_mismatch_count=payload.schema_mismatch_count,
        duplicate_rate=payload.duplicate_rate,
        quality_score=payload.quality_score,
        summary_json=json.dumps(payload.summary, sort_keys=True),
    )
    session.add(report)
    session.commit()
    session.refresh(report)

    return DatasetQualityReportResponse(
        report_id=report.id,
        dataset_version_id=report.dataset_version_id,
        null_rate=report.null_rate,
        schema_mismatch_count=report.schema_mismatch_count,
        duplicate_rate=report.duplicate_rate,
        quality_score=report.quality_score,
        summary=json.loads(report.summary_json),
        created_at=report.created_at,
    )


def get_latest_quality_report(session: Session, version_id: str) -> DatasetQualityReportResponse | None:
    report = (
        session.exec(
            select(DatasetQualityReport)
            .where(DatasetQualityReport.dataset_version_id == version_id)
            .order_by(DatasetQualityReport.created_at.desc())
        ).first()
    )
    if not report:
        return None

    return DatasetQualityReportResponse(
        report_id=report.id,
        dataset_version_id=report.dataset_version_id,
        null_rate=report.null_rate,
        schema_mismatch_count=report.schema_mismatch_count,
        duplicate_rate=report.duplicate_rate,
        quality_score=report.quality_score,
        summary=json.loads(report.summary_json),
        created_at=report.created_at,
    )
