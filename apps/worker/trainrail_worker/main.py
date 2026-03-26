import os
import time

from sqlmodel import Session

from trainrail_api.db import engine, init_db
from trainrail_worker.jobs.run_worker import process_next_queued_run


POLL_INTERVAL_SECONDS = int(os.getenv("TRAINRAIL_WORKER_POLL_INTERVAL", "5"))


def worker_loop() -> None:
    init_db()
    while True:
        with Session(engine) as session:
            processed = process_next_queued_run(session)

        if processed:
            print("[trainrail-worker] processed queued run")
        else:
            print("[trainrail-worker] no queued runs")

        time.sleep(POLL_INTERVAL_SECONDS)


if __name__ == "__main__":
    worker_loop()
