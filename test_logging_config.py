
import logging

from logging_config import setup_logging


def test_setup_logging_creates_log_file(tmp_path):
    logger = setup_logging(tmp_path)

    logger.info("Тестовая запись MarketFlow")

    log_file = tmp_path / "marketflow.log"

    assert log_file.exists()
    assert "Тестовая запись MarketFlow" in log_file.read_text(
        encoding="utf-8"
    )


def test_setup_logging_does_not_duplicate_handlers(tmp_path):
    logger = setup_logging(tmp_path)

    initial_handlers = len(logger.handlers)

    setup_logging(tmp_path)

    assert len(logger.handlers) == initial_handlers
