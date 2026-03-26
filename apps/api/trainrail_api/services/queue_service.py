import os

import redis

QUEUE_KEY = "trainrail:runs:queued"


def _get_client() -> redis.Redis | None:
    redis_url = os.getenv("TRAINRAIL_REDIS_URL")
    if not redis_url:
        return None
    return redis.Redis.from_url(redis_url, decode_responses=True)


def enqueue_run(run_id: str) -> bool:
    client = _get_client()
    if not client:
        return False

    try:
        client.rpush(QUEUE_KEY, run_id)
        return True
    except redis.RedisError:
        return False


def dequeue_run_id(timeout_seconds: int = 1) -> str | None:
    client = _get_client()
    if not client:
        return None

    try:
        item = client.blpop(QUEUE_KEY, timeout=timeout_seconds)
    except redis.RedisError:
        return None

    if not item:
        return None

    _, run_id = item
    return run_id
