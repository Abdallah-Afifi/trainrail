from trainrail_api.services.queue_service import dequeue_run_id, enqueue_run


def test_queue_service_no_redis_config(monkeypatch) -> None:
    monkeypatch.delenv("TRAINRAIL_REDIS_URL", raising=False)

    assert enqueue_run("run_abc") is False
    assert dequeue_run_id(timeout_seconds=0) is None
