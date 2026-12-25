
import multi_scanner
import pandas as pd

from multi_scanner import prepare_candles

import pytest

from multi_scanner import determine_trend


@pytest.mark.parametrize(
    ("ema20", "ema50", "expected"),
    [
        (110, 100, "UP"),
        (90, 100, "DOWN"),
        (100, 100, "SIDEWAYS"),
    ],
)
def test_determine_trend(ema20, ema50, expected):
    last = {
        "EMA20": ema20,
        "EMA50": ema50,
    }

    assert determine_trend(last) == expected
def test_prepare_candles_rejects_insufficient_data():
    class FakeExchange:
        def get_candles(self, **kwargs):
            return pd.DataFrame({
                "time": range(59),
                "open": [100.0] * 59,
                "high": [101.0] * 59,
                "low": [99.0] * 59,
                "close": [100.0] * 59,
                "volume": [10.0] * 59,
                "turnover": [1000.0] * 59,
            })

    with pytest.raises(
        ValueError,
        match="недостаточно свечей"
    ):
        prepare_candles(
            FakeExchange(),
            "BTCUSDT",
            "60"
        )

def test_prepare_candles_rejects_insufficient_closed_data(monkeypatch):
    import multi_scanner

    class FakeExchange:
        def get_candles(self, **kwargs):
            return pd.DataFrame({
                "time": range(60),
                "open": [100.0] * 60,
                "high": [101.0] * 60,
                "low": [99.0] * 60,
                "close": [100.0] * 60,
                "volume": [10.0] * 60,
                "turnover": [1000.0] * 60,
            })

    monkeypatch.setattr(
        multi_scanner,
        "get_closed_candles",
        lambda df, interval: df.iloc[:49].copy()
    )

    with pytest.raises(
        ValueError,
        match="недостаточно закрытых свечей"
    ):
        prepare_candles(
            FakeExchange(),
            "BTCUSDT",
            "60"
        )

@pytest.mark.parametrize(
    ("ema20_4h", "ema50_4h", "expected"),
    [
        (110, 100, "BUY_CONFIRMED"),
        (90, 100, "BUY_BLOCKED"),
        (100, 100, "BUY_BLOCKED"),
    ],
)
def test_scan_one_coin_checks_4h_trend(
    monkeypatch, ema20_4h, ema50_4h, expected
):
    df_1h = pd.DataFrame([{
        "close": 100.0,
        "EMA20": 110.0,
        "EMA50": 100.0,
        "RSI": 60.0,
    }])

    df_4h = pd.DataFrame([{
        "close": 100.0,
        "EMA20": ema20_4h,
        "EMA50": ema50_4h,
        "RSI": 60.0,
    }])

    def fake_prepare_candles(exchange, symbol, interval):
        if interval == "60":
            return df_1h
        return df_4h

    monkeypatch.setattr(
        multi_scanner,
        "prepare_candles",
        fake_prepare_candles
    )

    monkeypatch.setattr(
        multi_scanner,
        "analyze_market",
        lambda df: (80, ["Положительный тренд"])
    )

    monkeypatch.setattr(
        multi_scanner,
        "get_signal",
        lambda df: "BUY"
    )

    coin = {
        "symbol": "BTCUSDT",
        "turnover24h": 10_000_000,
        "spread_percent": 0.1,
    }

    result = multi_scanner.scan_one_coin(
        exchange=None,
        coin=coin
    )

    assert result["decision"] == expected
    assert result["signal"] == "BUY"
    assert result["status"] == "OK"

def test_scan_one_coin_returns_error_when_candle_loading_fails():
    coin = {
        "symbol": "BTCUSDT",
        "turnover24h": 10_000_000,
        "spread_percent": 0.1,
    }

    class FakeExchange:
        def get_candles(self, **kwargs):
            raise ConnectionError("Ошибка подключения к Bybit")

    result = multi_scanner.scan_one_coin(
        exchange=FakeExchange(),
        coin=coin
    )

    assert result["symbol"] == "BTCUSDT"
    assert result["status"] == "ERROR"
    assert result["signal"] == "ERROR"
    assert result["decision"] == "ERROR"
    assert "Ошибка подключения к Bybit" in result["reasons"]

@pytest.mark.parametrize("signal", ["HOLD", "SELL"])
def test_scan_one_coin_does_not_confirm_buy_without_buy_signal(
    monkeypatch, signal
):
    import multi_scanner

    coin = {
        "symbol": "BTCUSDT",
        "turnover24h": 10_000_000,
        "spread_percent": 0.1,
    }

    df = pd.DataFrame([{
        "close": 100,
        "EMA20": 105,
        "EMA50": 100,
        "RSI": 60,
    }])

    monkeypatch.setattr(
        multi_scanner,
        "prepare_candles",
        lambda *args, **kwargs: df
    )
    monkeypatch.setattr(
        multi_scanner,
        "analyze_market",
        lambda df: (80, ["Положительный тренд"])
    )
    monkeypatch.setattr(
        multi_scanner,
        "get_signal",
        lambda df: signal
    )

    result = multi_scanner.scan_one_coin(
        exchange=None,
        coin=coin
    )

    assert result["status"] == "OK"
    assert result["signal"] == signal
    assert result["trend_4h"] == "UP"
    assert result["decision"] == "NO_BUY"

def test_scan_market_sorts_results_by_decision(monkeypatch):
    import multi_scanner

    coins = [
        {"symbol": "BTCUSDT"},
        {"symbol": "ETHUSDT"},
        {"symbol": "SOLUSDT"},
        {"symbol": "XRPUSDT"},
    ]

    results_by_symbol = {
        "BTCUSDT": {
            "symbol": "BTCUSDT",
            "status": "OK",
            "signal": "HOLD",
            "trend_1h": "UP",
            "trend_4h": "UP",
            "decision": "NO_BUY",
            "decision_text": "Покупки нет",
            "score": 90,
        },
        "ETHUSDT": {
            "symbol": "ETHUSDT",
            "status": "OK",
            "signal": "BUY",
            "trend_1h": "UP",
            "trend_4h": "UP",
            "decision": "BUY_CONFIRMED",
            "decision_text": "Покупка подтверждена",
            "score": 60,
        },
        "SOLUSDT": {
            "symbol": "SOLUSDT",
            "status": "ERROR",
            "decision": "ERROR",
            "reasons": "Ошибка теста",
            "score": 0,
        },
        "XRPUSDT": {
            "symbol": "XRPUSDT",
            "status": "OK",
            "signal": "BUY",
            "trend_1h": "UP",
            "trend_4h": "DOWN",
            "decision": "BUY_BLOCKED",
            "decision_text": "Покупка заблокирована",
            "score": 80,
        },
    }

    class FakeExchange:
        def get_top_spot_symbols(self, **kwargs):
            return coins

    monkeypatch.setattr(
        multi_scanner,
        "Exchange",
        FakeExchange
    )
    monkeypatch.setattr(
        multi_scanner,
        "scan_one_coin",
        lambda exchange, coin: results_by_symbol[coin["symbol"]]
    )

    results = multi_scanner.scan_market()

    assert [item["symbol"] for item in results] == [
        "ETHUSDT",
        "XRPUSDT",
        "BTCUSDT",
        "SOLUSDT",
    ]

def test_scan_market_returns_empty_list_when_no_coins(monkeypatch):
    import multi_scanner

    class FakeExchange:
        def get_top_spot_symbols(self, **kwargs):
            return []

    monkeypatch.setattr(
        multi_scanner,
        "Exchange",
        FakeExchange
    )

    results = multi_scanner.scan_market()

    assert results == []

def test_scan_one_coin_handles_invalid_market_metadata():
    import multi_scanner

    coin = {
        "symbol": "BTCUSDT",
        "turnover24h": "invalid",
        "spread_percent": "invalid",
    }

    class FakeExchange:
        def get_candles(self, **kwargs):
            raise ConnectionError("Ошибка тестового подключения")

    result = multi_scanner.scan_one_coin(
        exchange=FakeExchange(),
        coin=coin
    )

    assert result["symbol"] == "BTCUSDT"
    assert result["status"] == "ERROR"
    assert result["decision"] == "ERROR"

@pytest.mark.parametrize(
    "value",
    ["invalid", "nan", "inf", "-inf", None]
)
def test_safe_float_returns_default_for_invalid_values(value):
    from multi_scanner import safe_float

    assert safe_float(value) == 0.0


def test_safe_float_converts_valid_number():
    from multi_scanner import safe_float

    assert safe_float("123.45") == 123.45

def test_safe_float_handles_overflow():
    from multi_scanner import safe_float

    huge_number = 10 ** 10000

    assert safe_float(huge_number) == 0.0