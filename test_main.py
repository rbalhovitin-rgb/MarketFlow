
import asyncio

import pandas as pd

import main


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
