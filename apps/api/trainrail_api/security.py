import os
import threading
import time

from fastapi import Header, HTTPException, Request

API_KEY_HEADER = "X-API-Key"
DEFAULT_API_KEY = "trainrail-local-dev-key"
DEFAULT_RATE_LIMIT_PER_MIN = 120
_RATE_LIMIT_STATE: dict[str, tuple[float, int]] = {}
_RATE_LIMIT_LOCK = threading.Lock()


def get_expected_api_key() -> str:
    return os.getenv("TRAINRAIL_API_KEY", DEFAULT_API_KEY)


def _rate_limit_per_min() -> int:
    raw = os.getenv("TRAINRAIL_RATE_LIMIT_PER_MIN", str(DEFAULT_RATE_LIMIT_PER_MIN))
    try:
        parsed = int(raw)
    except ValueError:
        return DEFAULT_RATE_LIMIT_PER_MIN
    return max(1, parsed)


def _enforce_rate_limit(identity: str) -> None:
    limit = _rate_limit_per_min()
    now = time.time()
    window_seconds = 60.0

    with _RATE_LIMIT_LOCK:
        window_start, count = _RATE_LIMIT_STATE.get(identity, (now, 0))
        if now - window_start >= window_seconds:
            window_start, count = now, 0

        if count >= limit:
            raise HTTPException(status_code=429, detail="Rate limit exceeded")

        _RATE_LIMIT_STATE[identity] = (window_start, count + 1)


def require_api_key(
    request: Request,
    x_api_key: str | None = Header(default=None, alias=API_KEY_HEADER),
) -> None:
    expected = get_expected_api_key()
    if x_api_key != expected:
        raise HTTPException(status_code=401, detail="Unauthorized")

    identity = f"{x_api_key}:{request.url.path}"
    _enforce_rate_limit(identity)


def reset_rate_limit_state_for_tests() -> None:
    with _RATE_LIMIT_LOCK:
        _RATE_LIMIT_STATE.clear()
