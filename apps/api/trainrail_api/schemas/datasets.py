from datetime import datetime

from pydantic import BaseModel, Field


class DatasetCreateRequest(BaseModel):
    name: str = Field(..., examples=["customer-support-v1"])
    description: str | None = Field(default=None)


class DatasetResponse(BaseModel):
    dataset_id: str
    name: str
    description: str | None = None
    created_at: datetime


class DatasetVersionCreateRequest(BaseModel):
    source_uri: str = Field(..., examples=["s3://datasets/support/train.parquet"])
    schema_definition: dict = Field(default_factory=dict)
    row_count: int = Field(..., ge=0)


class DatasetVersionResponse(BaseModel):
    dataset_version_id: str
    dataset_id: str
    source_uri: str
    row_count: int
    content_hash: str
    created_at: datetime


class DatasetQualityReportCreateRequest(BaseModel):
    null_rate: float = Field(..., ge=0.0, le=1.0)
    schema_mismatch_count: int = Field(..., ge=0)
    duplicate_rate: float = Field(..., ge=0.0, le=1.0)
    quality_score: int = Field(..., ge=0, le=100)
    summary: dict = Field(default_factory=dict)


class DatasetQualityReportResponse(BaseModel):
    report_id: str
    dataset_version_id: str
    null_rate: float
    schema_mismatch_count: int
    duplicate_rate: float
    quality_score: int
    summary: dict
    created_at: datetime


class DatasetReadinessResponse(BaseModel):
    dataset_version_id: str
    readiness_score: int = Field(..., ge=0, le=100)
    issue_categories: list[str] = Field(default_factory=list)
    checks: list[dict] = Field(default_factory=list)
    recommendation: str
    quality_report_id: str | None = None
