import asyncio
import os

import pytest

from trainrail_api.security import reset_rate_limit_state_for_tests


@pytest.fixture
def auth_headers() -> dict[str, str]:
    api_key = os.getenv("TRAINRAIL_API_KEY", "trainrail-local-dev-key")
    return {"X-API-Key": api_key}


@pytest.fixture(scope="session")
def event_loop():
    """Create an event loop for async tests."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture(autouse=True)
def _reset_rate_limit_state() -> None:
    reset_rate_limit_state_for_tests()
