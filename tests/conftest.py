import os

import pytest


@pytest.fixture
def auth_headers() -> dict[str, str]:
    api_key = os.getenv("TRAINRAIL_API_KEY", "trainrail-local-dev-key")
    return {"X-API-Key": api_key}
