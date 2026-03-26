import time


def worker_loop() -> None:
    # v0 placeholder worker loop for future queue integration.
    while True:
        print("[trainrail-worker] heartbeat")
        time.sleep(10)


if __name__ == "__main__":
    worker_loop()
