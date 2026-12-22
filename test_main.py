
import asyncio
from unittest.mock import AsyncMock

import pandas as pd

import main
marketflow_main = main


def test_check_signal_history_returns_closed_signals(monkeypatch):
    """Проверяем получение и обработку закрытых сигналов."""

    candles = pd.DataFrame({
        "time": [1000],
        "high": [105],
        "low": [95],
    })

    expected = [
        {
            "id": 1,
            "signal": "BUY",
            "result": "TP",
            "closed_at": "2026-12-22T10:00:00+00:00",
        }
    ]

    monkeypatch.setattr(
        main.exchange,
        "get_candles",
        lambda *args: candles,
    )

    monkeypatch.setattr(
        main,
        "get_closed_candles",
        lambda df, interval: df,
    )

    monkeypatch.setattr(
        main,
        "update_open_signals",
        lambda symbol, df: expected,
    )

    result = asyncio.run(main.check_signal_history())

    assert result == expected


def test_check_signal_history_returns_empty_when_no_candles(monkeypatch):
    """Проверяем поведение, если Bybit не вернул свечи."""

    monkeypatch.setattr(
        main.exchange,
        "get_candles",
        lambda *args: pd.DataFrame(),
    )

    result = asyncio.run(main.check_signal_history())

    assert result == []


def test_check_signal_history_passes_correct_parameters(monkeypatch):
    """Проверяем параметры загрузки свечей."""

    calls = []

    def fake_get_candles(*args):
        calls.append(args)
        return pd.DataFrame({
            "time": [1000],
            "high": [105],
            "low": [95],
        })

    monkeypatch.setattr(
        main.exchange,
        "get_candles",
        fake_get_candles,
    )

    monkeypatch.setattr(
        main,
        "get_closed_candles",
        lambda df, interval: df,
    )

    monkeypatch.setattr(
        main,
        "update_open_signals",
        lambda symbol, df: [],
    )

    asyncio.run(main.check_signal_history())

    assert calls == [(main.SYMBOL, main.TRADE_INTERVAL, main.CANDLE_LIMIT)]

def test_check_signal_history_reuses_provided_candles(monkeypatch):
    """Проверяем, что история сигналов не делает повторный запрос."""

    candles = pd.DataFrame({
        "time": [1000],
        "high": [105],
        "low": [95],
    })

    expected = [{"id": 1, "signal": "BUY", "result": "TP"}]

    monkeypatch.setattr(
        main.exchange,
        "get_candles",
        lambda *args: (_ for _ in ()).throw(
            AssertionError("Лишний запрос к Bybit")
        ),
    )
    monkeypatch.setattr(
        main,
        "get_closed_candles",
        lambda df, interval: df,
    )
    monkeypatch.setattr(
        main,
        "update_open_signals",
        lambda symbol, df: expected,
    )

    result = asyncio.run(
        main.check_signal_history(candles)
    )

    assert result == expected


def test_check_spot_position_reuses_provided_candles(monkeypatch):
    """Проверяем повторное использование свечей для позиции."""

    candles = pd.DataFrame({
        "time": [1000],
        "high": [105],
        "low": [95],
    })

    trade = {
        "status": "OPEN",
        "created_at": "1970-01-01T00:00:00+00:00",
    }

    expected = {"status": "SOLD"}

    monkeypatch.setattr(
        main,
        "get_wallet",
        lambda: {"open_positions": 1},
    )
    monkeypatch.setattr(
        main,
        "get_trade_history",
        lambda limit: [trade],
    )
    monkeypatch.setattr(
        main.exchange,
        "get_candles",
        lambda *args: (_ for _ in ()).throw(
            AssertionError("Лишний запрос к Bybit")
        ),
    )
    monkeypatch.setattr(
        main,
        "get_closed_candles",
        lambda df, interval: df,
    )
    monkeypatch.setattr(
        main,
        "check_position_exit",
        lambda high, low, fee_rate: expected,
    )

    result = asyncio.run(
        main.check_spot_position(candles)
    )

    assert result == expected

def test_safe_send_message_success(monkeypatch):
    send_message = AsyncMock(return_value=True)
    monkeypatch.setattr(
        marketflow_main,
        "send_message",
        send_message,
    )

    result = asyncio.run(
        marketflow_main.safe_send_message("Тест")
    )

    assert result is True
    send_message.assert_awaited_once_with("Тест")


def test_safe_send_message_handles_telegram_error(monkeypatch):
    send_message = AsyncMock(
        side_effect=ConnectionError("Telegram недоступен")
    )
    monkeypatch.setattr(
        marketflow_main,
        "send_message",
        send_message,
    )

    result = asyncio.run(
        marketflow_main.safe_send_message("Тест")
    )

    assert result is False
    send_message.assert_awaited_once_with("Тест")

def test_start_telegram_safely_success(monkeypatch):
    application = object()
    start_bot = AsyncMock(return_value=application)

    monkeypatch.setattr(
        marketflow_main,
        "start_telegram_bot",
        start_bot,
    )

    result = asyncio.run(
        marketflow_main.start_telegram_safely()
    )

    assert result is application
    start_bot.assert_awaited_once()


def test_start_telegram_safely_handles_connection_error(monkeypatch):
    start_bot = AsyncMock(
        side_effect=ConnectionError("Telegram недоступен")
    )

    monkeypatch.setattr(
        marketflow_main,
        "start_telegram_bot",
        start_bot,
    )

    result = asyncio.run(
        marketflow_main.start_telegram_safely()
    )

    assert result is None
    start_bot.assert_awaited_once()