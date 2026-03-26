from datetime import datetime

from pydantic import BaseModel, Field


class EnvironmentProfileCreateRequest(BaseModel):
    name: str = Field(..., examples=["pytorch-research"])
    description: str = Field(..., examples=["Standard profile for PyTorch experiments"])


class EnvironmentProfileResponse(BaseModel):
    environment_profile_id: str
    name: str
    description: str
    created_at: datetime


class EnvironmentProfileVersionCreateRequest(BaseModel):
    version_label: str = Field(..., examples=["v1.0.0"])
    framework: str = Field(..., examples=["pytorch-2.2"])
    cuda_version: str = Field(..., examples=["12.1"])
    python_version: str = Field(..., examples=["3.11"])
    toolchain: dict[str, str] = Field(default_factory=dict)


class EnvironmentProfileVersionResponse(BaseModel):
    environment_profile_version_id: str
    environment_profile_id: str
    version_label: str
    framework: str
    cuda_version: str
    python_version: str
    toolchain: dict[str, str]
    content_hash: str
    created_at: datetime


class EnvironmentCheckResult(BaseModel):
    name: str
    passed: bool
    detail: str


class EnvironmentValidationRequest(BaseModel):
    runtime_cuda_version: str | None = Field(default=None, examples=["12.1"])
    runtime_python_version: str | None = Field(default=None, examples=["3.11.8"])
    installed_packages: dict[str, str] = Field(default_factory=dict)


class EnvironmentValidationResponse(BaseModel):
    environment_profile_version_id: str
    result: str
    score: int
    checks: list[EnvironmentCheckResult]
    remediation: list[str]


class EnvironmentValidationRecordResponse(BaseModel):
    validation_id: str
    environment_profile_version_id: str
    result: str
    score: int
    checks: list[EnvironmentCheckResult]
    remediation: list[str]
    validated_at: datetime


class EnvironmentValidationRecordListResponse(BaseModel):
    items: list[EnvironmentValidationRecordResponse]
    total: int
    limit: int | None = None
    offset: int
    next_offset: int | None = None


class EnvironmentValidationSummaryResponse(BaseModel):
    environment_profile_version_id: str
    total_validations: int
    pass_count: int
    fail_count: int
    latest_result: str | None = None
    latest_validated_at: datetime | None = None
    average_score: float | None = None
    median_score: float | None = None
