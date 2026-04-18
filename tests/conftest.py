import os

import pytest

from trainrail_api.limiter_setup import limiter
from trainrail_api.security import reset_rate_limit_state_for_tests


@pytest.fixture
def auth_headers() -> dict[str, str]:
    api_key = os.getenv("TRAINRAIL_API_KEY", "trainrail-local-dev-key")
    return {"X-API-Key": api_key}


@pytest.fixture(autouse=True)
def _reset_rate_limit_state() -> None:
    """Reset rate limiter state before each test to prevent cross-test leakage."""
    # Reset slowapi's rate limiter storage
    limiter.reset()
    # Reset custom rate limit tracking
    reset_rate_limit_state_for_tests()
    yield
