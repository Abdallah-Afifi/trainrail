import json
from hashlib import sha256

from sqlmodel import Session, select

from trainrail_api.models.dataset import Dataset
from trainrail_api.models.dataset_quality_report import DatasetQualityReport
from trainrail_api.models.dataset_version import DatasetVersion
from trainrail_api.schemas.datasets import (
    DatasetCreateRequest,
    DatasetReadinessResponse,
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

    # Auto-generate readiness report so every dataset version has baseline quality signals.
    auto_report = _build_readiness_report(payload)
    create_quality_report(
        session,
        version.id,
        DatasetQualityReportCreateRequest(
            null_rate=auto_report["null_rate"],
            schema_mismatch_count=auto_report["schema_mismatch_count"],
            duplicate_rate=auto_report["duplicate_rate"],
            quality_score=auto_report["quality_score"],
            summary=auto_report["summary"],
        ),
    )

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


def get_dataset_readiness(session: Session, version_id: str) -> DatasetReadinessResponse | None:
    latest_report = get_latest_quality_report(session, version_id)
    if not latest_report:
        return None

    summary = latest_report.summary or {}
    issue_categories = summary.get("issue_categories", [])
    checks = summary.get("checks", [])
    raw_readiness_score = summary.get("readiness_score") if isinstance(summary, dict) else None
    if raw_readiness_score is None:
        readiness_score = int(latest_report.quality_score)
    else:
        try:
            readiness_score = int(raw_readiness_score)
        except (TypeError, ValueError):
            readiness_score = int(latest_report.quality_score)
    recommendation = _recommendation_for_score(readiness_score)

    return DatasetReadinessResponse(
        dataset_version_id=version_id,
        readiness_score=readiness_score,
        issue_categories=issue_categories,
        checks=checks,
        recommendation=recommendation,
        quality_report_id=latest_report.report_id,
    )


def _build_readiness_report(payload: DatasetVersionCreateRequest) -> dict:
    schema_columns = payload.schema_definition.get("columns", []) if payload.schema_definition else []
    issue_categories: list[str] = []
    checks: list[dict] = []
    score = 100

    if not schema_columns:
        score -= 35
        issue_categories.append("schema_missing_columns")
        checks.append({"name": "schema_columns_present", "result": "fail"})
    else:
        checks.append({"name": "schema_columns_present", "result": "pass", "count": len(schema_columns)})

    if payload.row_count < 1000:
        score -= 20
        issue_categories.append("low_row_count")
        checks.append({"name": "minimum_row_count", "result": "warn", "row_count": payload.row_count})
    else:
        checks.append({"name": "minimum_row_count", "result": "pass", "row_count": payload.row_count})

    if not payload.source_uri.startswith(("s3://", "gs://", "https://", "http://")):
        score -= 10
        issue_categories.append("non_standard_source_uri")
        checks.append({"name": "source_uri_format", "result": "warn"})
    else:
        checks.append({"name": "source_uri_format", "result": "pass"})

    if "prompt" not in schema_columns:
        score -= 15
        issue_categories.append("missing_prompt_column")
    if not ({"response", "chosen", "rejected"} & set(schema_columns)):
        score -= 15
        issue_categories.append("missing_target_columns")

    score = max(0, min(100, score))
    duplicate_rate = 0.08 if payload.row_count < 500 else 0.02
    null_rate = 0.05 if not schema_columns else 0.01
    schema_mismatch_count = 0 if schema_columns else 1

    return {
        "null_rate": null_rate,
        "schema_mismatch_count": schema_mismatch_count,
        "duplicate_rate": duplicate_rate,
        "quality_score": score,
        "summary": {
            "readiness_score": score,
            "issue_categories": issue_categories,
            "checks": checks,
        },
    }


def _recommendation_for_score(score: int) -> str:
    if score >= 85:
        return "Ready for training"
    if score >= 60:
        return "Usable with caution; address warnings before large runs"
    return "Not ready; fix dataset readiness issues before launch"
