
import asyncio
from unittest.mock import AsyncMock, MagicMock, call

import pytest
import telegram_bot
from telegram.error import BadRequest, NetworkError, RetryAfter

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

def test_send_message_retries_after_network_error(monkeypatch):
    bot = MagicMock()
    bot.__aenter__ = AsyncMock(return_value=bot)
    bot.__aexit__ = AsyncMock(return_value=False)
    bot.send_message = AsyncMock(
        side_effect=[NetworkError("network error"), None]
    )

    monkeypatch.setattr(
        telegram_bot,
        "Bot",
        MagicMock(return_value=bot),
    )

    sleep = AsyncMock()
    monkeypatch.setattr(telegram_bot.asyncio, "sleep", sleep)

    result = asyncio.run(telegram_bot.send_message("Тест"))

    assert result is True
    assert bot.send_message.await_count == 2
    sleep.assert_awaited_once_with(2)


def test_send_message_stops_after_three_network_errors(monkeypatch):
    bot = MagicMock()
    bot.__aenter__ = AsyncMock(return_value=bot)
    bot.__aexit__ = AsyncMock(return_value=False)
    bot.send_message = AsyncMock(
        side_effect=NetworkError("network error")
    )

    monkeypatch.setattr(
        telegram_bot,
        "Bot",
        MagicMock(return_value=bot),
    )

    sleep = AsyncMock()
    monkeypatch.setattr(telegram_bot.asyncio, "sleep", sleep)

    with pytest.raises(NetworkError):
        asyncio.run(telegram_bot.send_message("Тест"))

    assert bot.send_message.await_count == 3
    sleep.assert_has_awaits([call(2), call(4)])

def test_send_message_retries_after_telegram_rate_limit(monkeypatch):
    bot = MagicMock()
    bot.__aenter__ = AsyncMock(return_value=bot)
    bot.__aexit__ = AsyncMock(return_value=False)
    bot.send_message = AsyncMock(
        side_effect=[RetryAfter(3), None]
    )

    monkeypatch.setattr(
        telegram_bot,
        "Bot",
        MagicMock(return_value=bot),
    )

    sleep = AsyncMock()
    monkeypatch.setattr(telegram_bot.asyncio, "sleep", sleep)

    result = asyncio.run(telegram_bot.send_message("Тест"))

    assert result is True
    assert bot.send_message.await_count == 2
    sleep.assert_awaited_once_with(3.0)

def test_send_message_does_not_retry_bad_request(monkeypatch):
    bot = MagicMock()
    bot.__aenter__ = AsyncMock(return_value=bot)
    bot.__aexit__ = AsyncMock(return_value=False)
    bot.send_message = AsyncMock(
        side_effect=BadRequest("Неправильный запрос")
    )

    monkeypatch.setattr(
        telegram_bot,
        "Bot",
        MagicMock(return_value=bot),
    )

    sleep = AsyncMock()
    monkeypatch.setattr(telegram_bot.asyncio, "sleep", sleep)

    with pytest.raises(BadRequest):
        asyncio.run(telegram_bot.send_message("Тест"))

    assert bot.send_message.await_count == 1
    sleep.assert_not_awaited()

def test_send_message_stops_after_three_rate_limits(monkeypatch):
    bot = MagicMock()
    bot.__aenter__ = AsyncMock(return_value=bot)
    bot.__aexit__ = AsyncMock(return_value=False)
    bot.send_message = AsyncMock(
        side_effect=RetryAfter(3)
    )

    monkeypatch.setattr(
        telegram_bot,
        "Bot",
        MagicMock(return_value=bot),
    )

    sleep = AsyncMock()
    monkeypatch.setattr(telegram_bot.asyncio, "sleep", sleep)

    with pytest.raises(RetryAfter):
        asyncio.run(telegram_bot.send_message("Тест"))

    assert bot.send_message.await_count == 3
    sleep.assert_has_awaits([call(3.0), call(3.0)])