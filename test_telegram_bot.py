
import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock, call

import telegram_bot


def test_stop_telegram_bot_stops_all_components():
    """Проверяем последовательность остановки Telegram."""

    application = MagicMock()
    application.updater.stop = AsyncMock()
    application.stop = AsyncMock()
    application.shutdown = AsyncMock()

    asyncio.run(telegram_bot.stop_telegram_bot(application))

    application.updater.stop.assert_awaited_once()
    application.stop.assert_awaited_once()
    application.shutdown.assert_awaited_once()


def test_start_telegram_bot_initializes_and_starts_application(monkeypatch):
    """Проверяем последовательность запуска Telegram."""

    application = MagicMock()
    application.initialize = AsyncMock()
    application.start = AsyncMock()
    application.updater.start_polling = AsyncMock()

    builder = MagicMock()
    builder.token.return_value = builder
    builder.build.return_value = application

    monkeypatch.setattr(
        telegram_bot.Application,
        "builder",
        MagicMock(return_value=builder),
    )

    result = asyncio.run(telegram_bot.start_telegram_bot())

    builder.token.assert_called_once_with(telegram_bot.BOT_TOKEN)
    builder.build.assert_called_once()

    application.initialize.assert_awaited_once()
    application.start.assert_awaited_once()
    application.updater.start_polling.assert_awaited_once()

    assert result is application

def test_start_telegram_bot_cleans_up_if_polling_fails(monkeypatch):
    """Проверяем очистку ресурсов при ошибке запуска Telegram."""

    application = MagicMock()
    application.initialize = AsyncMock()
    application.start = AsyncMock()
    application.updater.start_polling = AsyncMock(
        side_effect=RuntimeError("polling failed")
    )

    # Имитируем частично запущенное приложение.
    application.running = True
    application.updater.running = True
    application.updater.stop = AsyncMock()
    application.stop = AsyncMock()
    application.shutdown = AsyncMock()

    builder = MagicMock()
    builder.token.return_value = builder
    builder.build.return_value = application

    monkeypatch.setattr(
        telegram_bot.Application,
        "builder",
        MagicMock(return_value=builder),
    )

    with pytest.raises(RuntimeError, match="polling failed"):
        asyncio.run(telegram_bot.start_telegram_bot())

    application.updater.stop.assert_awaited_once()
    application.stop.assert_awaited_once()
    application.shutdown.assert_awaited_once()