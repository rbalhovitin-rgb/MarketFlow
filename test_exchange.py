import pandas as pd
import pytest

from exchange import Exchange


def test_exchange_uses_spot_category():
    exchange = Exchange.__new__(Exchange)

    assert exchange.CATEGORY == "spot"


def test_get_price_returns_last_price(monkeypatch):
    exchange = Exchange.__new__(Exchange)

    def fake_get_tickers(**kwargs):
        assert kwargs == {
            "category": "spot",
            "symbol": "BTCUSDT",
        }
        return {
            "result": {
                "list": [{"lastPrice": "50000"}]
            }
        }

    monkeypatch.setattr(
        exchange,
        "session",
        type("FakeSession", (), {
            "get_tickers": staticmethod(fake_get_tickers)
        })(),
        raising=False,
    )

    assert exchange.get_price("BTCUSDT") == 50000.0


def test_get_price_raises_error_when_data_is_empty(monkeypatch):
    exchange = Exchange.__new__(Exchange)

    class FakeSession:
        def get_tickers(self, **kwargs):
            return {"result": {"list": []}}

    monkeypatch.setattr(exchange, "session", FakeSession(), raising=False)

    with pytest.raises(ValueError, match="Bybit не вернул цену"):
        exchange.get_price("BTCUSDT")


def test_get_candles_returns_dataframe_in_chronological_order(monkeypatch):
    exchange = Exchange.__new__(Exchange)

    class FakeSession:
        def get_kline(self, **kwargs):
            return {
                "result": {
                    "list": [
                        ["2000", "20", "22", "19", "21", "100", "2100"],
                        ["1000", "10", "12", "9", "11", "50", "550"],
                    ]
                }
            }

    monkeypatch.setattr(exchange, "session", FakeSession(), raising=False)

    df = exchange.get_candles("BTCUSDT")

    assert isinstance(df, pd.DataFrame)
    assert len(df) == 2
    assert df.iloc[0]["time"] == 1000
    assert df.iloc[1]["time"] == 2000
    assert df.iloc[0]["close"] == 11.0
    assert df.iloc[1]["close"] == 21.0


def test_get_candles_raises_error_when_data_is_empty(monkeypatch):
    exchange = Exchange.__new__(Exchange)

    class FakeSession:
        def get_kline(self, **kwargs):
            return {"result": {"list": []}}

    monkeypatch.setattr(exchange, "session", FakeSession(), raising=False)

    with pytest.raises(ValueError, match="Bybit не вернул свечи"):
        exchange.get_candles("BTCUSDT")


def test_exchange_enables_network_retries(monkeypatch):
    captured = {}

    class FakeHTTP:
        def __init__(self, **kwargs):
            captured.update(kwargs)

    monkeypatch.setattr("exchange.HTTP", FakeHTTP)

    Exchange()

    assert captured == {
        "testnet": False,
        "force_retry": True,
        "max_retries": 3,
        "retry_delay": 3,
    }

def test_get_candles_returns_time_as_milliseconds(monkeypatch):
    exchange = Exchange.__new__(Exchange)

    class FakeSession:
        def get_kline(self, **kwargs):
            return {
                "result": {
                    "list": [
                        ["1766000000000", "20", "22", "19", "21", "100", "2100"],
                    ]
                }
            }

    monkeypatch.setattr(exchange, "session", FakeSession(), raising=False)

    df = exchange.get_candles("BTCUSDT")

    assert int(df.iloc[0]["time"]) == 1766000000000
    assert pd.api.types.is_integer_dtype(df["time"])
@pytest.mark.parametrize(
    "price",
    ["0", "-100", "nan", "inf", "-inf"]
)
def test_get_price_rejects_invalid_price(monkeypatch, price):
    exchange = Exchange.__new__(Exchange)

    class FakeSession:
        def get_tickers(self, **kwargs):
            return {
                "result": {
                    "list": [{"lastPrice": price}]
                }
            }

    monkeypatch.setattr(exchange, "session", FakeSession(), raising=False)

    with pytest.raises(ValueError, match="Некорректная цена"):
        exchange.get_price("BTCUSDT")
@pytest.mark.parametrize(
    "response",
    [
        None,
        {},
        {"result": None},
        {"result": {"list": None}},
        {"result": {"list": "invalid"}},
        {"result": {"list": ["invalid"]}},
        {"result": {"list": [None]}},
        {"result": {"list": [{}]}},
    ],
)
def test_get_price_rejects_malformed_response(monkeypatch, response):
    exchange = Exchange.__new__(Exchange)

    class FakeSession:
        def get_tickers(self, **kwargs):
            return response

    monkeypatch.setattr(exchange, "session", FakeSession(), raising=False)

    with pytest.raises(ValueError):
        exchange.get_price("BTCUSDT")