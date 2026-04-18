from typing import Optional
from pydantic import BaseModel


class UploadFileResponse(BaseModel):
    """Response for successful file upload."""
    upload_id: str  # Unique upload identifier (upl_xxxxxxxxxxxxxxxx)
    filename: str  # Original filename
    extension: str  # Normalized extension (.jpg, .csv, etc.)
    size_bytes: int  # File size in bytes
    storage_path: str  # Internal storage path
    warning: Optional[str] = None  # Security warning if present (e.g., pickle RCE risk)
