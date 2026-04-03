import os
import time

from sqlmodel import Session

from trainrail_api.db import engine, init_db
from trainrail_api.services.queue_service import dequeue_run_id
from trainrail_worker.jobs.run_worker import process_next_queued_run, process_run_by_id


POLL_INTERVAL_SECONDS = int(os.getenv("TRAINRAIL_WORKER_POLL_INTERVAL", "5"))


def worker_loop() -> None:
    init_db()
    while True:
        run_id = dequeue_run_id(timeout_seconds=1)

        with Session(engine) as session:
            if run_id:
                processed = process_run_by_id(session, run_id)
            else:
                # Fallback supports local mode when Redis is not configured.
                processed = process_next_queued_run(session)

        if processed:
            print("[trainrail-worker] processed queued run")
        else:
            print("[trainrail-worker] no queued runs")

        time.sleep(POLL_INTERVAL_SECONDS)


if __name__ == "__main__":
    worker_loop()
