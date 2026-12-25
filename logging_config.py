
import hashlib
import logging
import sys
import tempfile
from pathlib import Path


def setup_logging(log_dir="logs"):
    """Настраивает запись событий MarketFlow в консоль и файл."""

    requested_dir = Path(log_dir).resolve()
    default_log_dir = Path("logs").resolve()

    # Во время pytest направляем стандартный журнал в отдельную папку.
    if requested_dir == default_log_dir and "pytest" in sys.modules:
        log_dir = Path(tempfile.gettempdir()) / "marketflow-pytest-logs"

    log_dir = Path(log_dir).resolve()
    log_dir.mkdir(parents=True, exist_ok=True)

    log_file = (log_dir / "marketflow.log").resolve()

    if requested_dir == default_log_dir:
        logger_name = "marketflow"
    else:
        suffix = hashlib.sha256(
            str(log_file).encode("utf-8")
        ).hexdigest()[:12]
        logger_name = f"marketflow.test.{suffix}"

    logger = logging.getLogger(logger_name)
    logger.setLevel(logging.INFO)
    logger.propagate = False

    for handler in logger.handlers:
        if (
            isinstance(handler, logging.FileHandler)
            and Path(handler.baseFilename).resolve() == log_file
        ):
            return logger

    for handler in logger.handlers[:]:
        logger.removeHandler(handler)
        handler.close()

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = logging.FileHandler(
        log_file,
        encoding="utf-8",
    )
    file_handler.setLevel(logging.INFO)
    file_handler.setFormatter(formatter)

    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)

    return logger
