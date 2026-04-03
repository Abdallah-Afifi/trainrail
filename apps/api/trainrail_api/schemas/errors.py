from pydantic import BaseModel, Field


class ErrorEnvelope(BaseModel):
    error: str
    message: str
    details: list[dict] = Field(default_factory=list)
