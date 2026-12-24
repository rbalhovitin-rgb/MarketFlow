
import logging
from pathlib import Path


def setup_logging(log_dir="logs"):
    """Настраивает запись событий MarketFlow в консоль и файл."""

    log_dir = Path(log_dir)
    log_dir.mkdir(exist_ok=True)

    log_file = log_dir / "marketflow.log"

    logger = logging.getLogger("marketflow")
    logger.setLevel(logging.INFO)

    # Не добавляем обработчики повторно при повторном вызове функции.
    if logger.handlers:
        return logger

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # Запись журнала в файл.
    file_handler = logging.FileHandler(
        log_file,
        encoding="utf-8",
    )
    file_handler.setLevel(logging.INFO)
    file_handler.setFormatter(formatter)

    # Вывод журнала в терминал.
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)

    return logger
