import os

from fastapi import Header, HTTPException

API_KEY_HEADER = "X-API-Key"
DEFAULT_API_KEY = "trainrail-local-dev-key"


def get_expected_api_key() -> str:
    return os.getenv("TRAINRAIL_API_KEY", DEFAULT_API_KEY)


def require_api_key(x_api_key: str | None = Header(default=None, alias=API_KEY_HEADER)) -> None:
    expected = get_expected_api_key()
    if x_api_key != expected:
        raise HTTPException(status_code=401, detail="Unauthorized")
