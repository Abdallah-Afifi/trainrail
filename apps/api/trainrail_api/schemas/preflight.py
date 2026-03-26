from pydantic import BaseModel, Field


class PreflightRequest(BaseModel):
    instance_type: str = Field(..., examples=["g5.2xlarge"])
    image: str = Field(..., examples=["nvidia/cuda:12.1.0-runtime-ubuntu22.04"])
    framework: str = Field(..., examples=["pytorch-2.2"])
    script_path: str = Field(..., examples=["train.py"])


class CheckResult(BaseModel):
    name: str
    passed: bool
    detail: str


class PreflightResponse(BaseModel):
    result: str
    score: int
    checks: list[CheckResult]
    remediation: list[str]
