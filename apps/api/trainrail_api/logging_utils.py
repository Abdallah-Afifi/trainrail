import json
import logging


def setup_logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")


def log_structured(logger: logging.Logger, level: str, event: str, **fields: object) -> None:
    payload = {"event": event, **fields}
    message = json.dumps(payload, sort_keys=True)

    if level == "error":
        logger.error(message)
    elif level == "warning":
        logger.warning(message)
    else:
        logger.info(message)
