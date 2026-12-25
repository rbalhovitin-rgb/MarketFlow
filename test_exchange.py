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

def test_get_top_spot_symbols_filters_and_sorts_pairs(monkeypatch):
    exchange = Exchange.__new__(Exchange)

    instruments = [
        {
            "symbol": "BTCUSDT",
            "baseCoin": "BTC",
            "quoteCoin": "USDT",
            "status": "Trading",
        },
        {
            "symbol": "ETHUSDT",
            "baseCoin": "ETH",
            "quoteCoin": "USDT",
            "status": "Trading",
        },
        {
            "symbol": "USDCUSDT",
            "baseCoin": "USDC",
            "quoteCoin": "USDT",
            "status": "Trading",
        },
        {
            "symbol": "XRPUSDT",
            "baseCoin": "XRP",
            "quoteCoin": "USDT",
            "status": "Trading",
        },
    ]

    tickers = [
        {
            "symbol": "BTCUSDT",
            "turnover24h": "10000000",
            "lastPrice": "50000",
            "bid1Price": "49950",
            "ask1Price": "50050",
        },
        {
            "symbol": "ETHUSDT",
            "turnover24h": "8000000",
            "lastPrice": "3000",
            "bid1Price": "2997",
            "ask1Price": "3003",
        },
        {
            "symbol": "USDCUSDT",
            "turnover24h": "20000000",
            "lastPrice": "1",
            "bid1Price": "0.999",
            "ask1Price": "1.001",
        },
        {
            "symbol": "XRPUSDT",
            "turnover24h": "1000000",
            "lastPrice": "2",
            "bid1Price": "1.999",
            "ask1Price": "2.001",
        },
    ]

    class FakeSession:
        def get_instruments_info(self, **kwargs):
            return {
                "result": {
                    "list": instruments,
                    "nextPageCursor": "",
                }
            }

        def get_tickers(self, **kwargs):
            return {
                "result": {
                    "list": tickers,
                }
            }

    monkeypatch.setattr(exchange, "session", FakeSession(), raising=False)

    result = exchange.get_top_spot_symbols(limit=1)

    assert len(result) == 1
    assert result[0]["symbol"] == "BTCUSDT"
    assert result[0]["base_coin"] == "BTC"
    assert result[0]["price"] == 50000.0
    assert result[0]["turnover24h"] == 10000000.0

@pytest.mark.parametrize(
    "response",
    [
        None,
        {},
        {"result": None},
        {"result": {"list": None}},
        {"result": {"list": "invalid"}},
        {"result": {"list": [None]}},
    ],
)
def test_get_top_spot_symbols_rejects_malformed_instruments_response(
    monkeypatch, response
):
    exchange = Exchange.__new__(Exchange)

    class FakeSession:
        def get_instruments_info(self, **kwargs):
            return response

        def get_tickers(self, **kwargs):
            return {"result": {"list": []}}

    monkeypatch.setattr(exchange, "session", FakeSession(), raising=False)

    with pytest.raises(ValueError):
        exchange.get_top_spot_symbols()


@pytest.mark.parametrize(
    "response",
    [
        None,
        {},
        {"result": None},
        {"result": {"list": None}},
        {"result": {"list": "invalid"}},
        {"result": {"list": [None]}},
    ],
)
def test_get_top_spot_symbols_rejects_malformed_ticker_response(
    monkeypatch, response
):
    exchange = Exchange.__new__(Exchange)

    class FakeSession:
        def get_instruments_info(self, **kwargs):
            return {
                "result": {
                    "list": [
                        {
                            "symbol": "BTCUSDT",
                            "baseCoin": "BTC",
                            "quoteCoin": "USDT",
                            "status": "Trading",
                        }
                    ],
                    "nextPageCursor": "",
                }
            }

        def get_tickers(self, **kwargs):
            return response

    monkeypatch.setattr(exchange, "session", FakeSession(), raising=False)

    with pytest.raises(ValueError):
        exchange.get_top_spot_symbols()

@pytest.mark.parametrize(
    "field,value",
    [
        ("turnover24h", "nan"),
        ("turnover24h", "inf"),
        ("turnover24h", "-1"),
        ("lastPrice", "nan"),
        ("lastPrice", "inf"),
        ("lastPrice", "0"),
        ("bid1Price", "nan"),
        ("bid1Price", "0"),
        ("ask1Price", "inf"),
        ("ask1Price", "0"),
    ],
)
def test_get_top_spot_symbols_skips_invalid_ticker_values(
    monkeypatch, field, value
):
    exchange = Exchange.__new__(Exchange)

    instruments = [
        {
            "symbol": "BTCUSDT",
            "baseCoin": "BTC",
            "quoteCoin": "USDT",
            "status": "Trading",
        }
    ]

    ticker = {
        "symbol": "BTCUSDT",
        "turnover24h": "10000000",
        "lastPrice": "50000",
        "bid1Price": "49950",
        "ask1Price": "50050",
    }
    ticker[field] = value

    class FakeSession:
        def get_instruments_info(self, **kwargs):
            return {
                "result": {
                    "list": instruments,
                    "nextPageCursor": "",
                }
            }

        def get_tickers(self, **kwargs):
            return {"result": {"list": [ticker]}}

    monkeypatch.setattr(exchange, "session", FakeSession(), raising=False)

    result = exchange.get_top_spot_symbols()

    assert result == []
@pytest.mark.parametrize(
    "kwargs",
    [
        {"limit": 0},
        {"limit": -1},
        {"limit": 101},
        {"limit": True},
        {"limit": 1.5},
        {"limit": "10"},
        {"min_turnover": -1},
        {"min_turnover": True},
        {"min_turnover": float("nan")},
        {"min_turnover": float("inf")},
        {"max_spread_percent": -1},
        {"max_spread_percent": True},
        {"max_spread_percent": float("nan")},
        {"max_spread_percent": float("inf")},
    ],
)
def test_get_top_spot_symbols_rejects_invalid_arguments(kwargs):
    exchange = Exchange.__new__(Exchange)

    with pytest.raises(ValueError):
        exchange.get_top_spot_symbols(**kwargs)
@pytest.mark.parametrize(
    "response",
    [
        None,
        {},
        {"result": None},
        {"result": {"list": None}},
        {"result": {"list": "invalid"}},
        {"result": {"list": [None]}},
    ],
)
def test_get_top_spot_symbols_rejects_malformed_instrument_response(
    monkeypatch, response
):
    exchange = Exchange.__new__(Exchange)

    class FakeSession:
        def get_instruments_info(self, **kwargs):
            return response

        def get_tickers(self, **kwargs):
            raise AssertionError(
                "Запрос тикеров не должен выполняться"
            )

    monkeypatch.setattr(
        exchange, "session", FakeSession(), raising=False
    )

    with pytest.raises(ValueError):
        exchange.get_top_spot_symbols()
@pytest.mark.parametrize(
    "response",
    [
        None,
        {},
        {"result": None},
        {"result": {"list": None}},
        {"result": {"list": "invalid"}},
        {"result": {"list": [None]}},
        {"result": {"list": [{}]}},
        {"result": {"list": [{"symbol": 123}]}},
    ],
)
def test_get_top_spot_symbols_rejects_malformed_ticker_response(
    monkeypatch, response
):
    exchange = Exchange.__new__(Exchange)

    class FakeSession:
        def get_instruments_info(self, **kwargs):
            return {
                "result": {
                    "list": [
                        {
                            "symbol": "BTCUSDT",
                            "baseCoin": "BTC",
                            "quoteCoin": "USDT",
                            "status": "Trading",
                        }
                    ],
                    "nextPageCursor": "",
                }
            }

        def get_tickers(self, **kwargs):
            return response

    monkeypatch.setattr(
        exchange, "session", FakeSession(), raising=False
    )

    with pytest.raises(ValueError):
        exchange.get_top_spot_symbols()
def test_get_top_spot_symbols_skips_invalid_ticker_and_keeps_valid_ones(
    monkeypatch,
):
    exchange = Exchange.__new__(Exchange)

    instruments = [
        {
            "symbol": "BTCUSDT",
            "baseCoin": "BTC",
            "quoteCoin": "USDT",
            "status": "Trading",
        },
        {
            "symbol": "ETHUSDT",
            "baseCoin": "ETH",
            "quoteCoin": "USDT",
            "status": "Trading",
        },
    ]

    tickers = [
        {
            "symbol": "BTCUSDT",
            "turnover24h": "nan",
            "lastPrice": "50000",
            "bid1Price": "49950",
            "ask1Price": "50050",
        },
        {
            "symbol": "ETHUSDT",
            "turnover24h": "10000000",
            "lastPrice": "3000",
            "bid1Price": "2999",
            "ask1Price": "3001",
        },
    ]

    class FakeSession:
        def get_instruments_info(self, **kwargs):
            return {
                "result": {
                    "list": instruments,
                    "nextPageCursor": "",
                }
            }

        def get_tickers(self, **kwargs):
            return {"result": {"list": tickers}}

    monkeypatch.setattr(
        exchange, "session", FakeSession(), raising=False
    )

    result = exchange.get_top_spot_symbols()

    assert len(result) == 1
    assert result[0]["symbol"] == "ETHUSDT"
def test_get_top_spot_symbols_loads_multiple_pages(monkeypatch):
    exchange = Exchange.__new__(Exchange)

    requests = []

    class FakeSession:
        def get_instruments_info(self, **kwargs):
            requests.append(kwargs.get("cursor"))

            if kwargs.get("cursor") is None:
                return {
                    "result": {
                        "list": [
                            {
                                "symbol": "BTCUSDT",
                                "baseCoin": "BTC",
                                "quoteCoin": "USDT",
                                "status": "Trading",
                            }
                        ],
                        "nextPageCursor": "page2",
                    }
                }

            return {
                "result": {
                    "list": [
                        {
                            "symbol": "ETHUSDT",
                            "baseCoin": "ETH",
                            "quoteCoin": "USDT",
                            "status": "Trading",
                        }
                    ],
                    "nextPageCursor": "",
                }
            }

        def get_tickers(self, **kwargs):
            return {
                "result": {
                    "list": [
                        {
                            "symbol": "BTCUSDT",
                            "turnover24h": "10000000",
                            "lastPrice": "50000",
                            "bid1Price": "49950",
                            "ask1Price": "50050",
                        },
                        {
                            "symbol": "ETHUSDT",
                            "turnover24h": "10000000",
                            "lastPrice": "3000",
                            "bid1Price": "2999",
                            "ask1Price": "3001",
                        },
                    ]
                }
            }

    monkeypatch.setattr(
        exchange, "session", FakeSession(), raising=False
    )

    result = exchange.get_top_spot_symbols()

    assert requests == [None, "page2"]
    assert {item["symbol"] for item in result} == {
        "BTCUSDT",
        "ETHUSDT",
    }
def test_get_top_spot_symbols_rejects_repeated_pagination_cursor(
    monkeypatch,
):
    exchange = Exchange.__new__(Exchange)

    requests = []

    class FakeSession:
        def get_instruments_info(self, **kwargs):
            requests.append(kwargs.get("cursor"))

            return {
                "result": {
                    "list": [],
                    "nextPageCursor": "page2",
                }
            }

        def get_tickers(self, **kwargs):
            raise AssertionError(
                "Запрос тикеров не должен выполняться"
            )

    monkeypatch.setattr(
        exchange, "session", FakeSession(), raising=False
    )

    with pytest.raises(
        ValueError,
        match="повторяющийся курсор",
    ):
        exchange.get_top_spot_symbols()

    assert requests == [None, "page2"]
@pytest.mark.parametrize(
    "cursor",
    [
        123,
        [],
        {},
        True,
    ],
)
def test_get_top_spot_symbols_rejects_invalid_pagination_cursor(
    monkeypatch, cursor
):
    exchange = Exchange.__new__(Exchange)

    class FakeSession:
        def get_instruments_info(self, **kwargs):
            return {
                "result": {
                    "list": [],
                    "nextPageCursor": cursor,
                }
            }

        def get_tickers(self, **kwargs):
            raise AssertionError(
                "Запрос тикеров не должен выполняться"
            )

    monkeypatch.setattr(
        exchange, "session", FakeSession(), raising=False
    )

    with pytest.raises(
        ValueError,
        match="Некорректный курсор пагинации",
    ):
        exchange.get_top_spot_symbols()
def test_get_top_spot_symbols_stops_after_max_pages(monkeypatch):
    exchange = Exchange.__new__(Exchange)

    requests = []

    class FakeSession:
        def get_instruments_info(self, **kwargs):
            requests.append(kwargs.get("cursor"))

            return {
                "result": {
                    "list": [],
                    "nextPageCursor": f"page{len(requests) + 1}",
                }
            }

        def get_tickers(self, **kwargs):
            raise AssertionError(
                "Запрос тикеров не должен выполняться"
            )

    monkeypatch.setattr(
        exchange, "session", FakeSession(), raising=False
    )

    with pytest.raises(
        ValueError,
        match="Превышено максимальное количество страниц",
    ):
        exchange.get_top_spot_symbols()

    assert len(requests) == 20
@pytest.mark.parametrize(
    "field,value",
    [
        ("symbol", None),
        ("symbol", 123),
        ("symbol", ""),
        ("baseCoin", None),
        ("baseCoin", 123),
        ("baseCoin", ""),
        ("quoteCoin", None),
        ("quoteCoin", 123),
        ("quoteCoin", ""),
        ("status", None),
        ("status", 123),
        ("status", ""),
    ],
)
def test_get_top_spot_symbols_skips_invalid_instrument_fields(
    monkeypatch, field, value
):
    exchange = Exchange.__new__(Exchange)

    instrument = {
        "symbol": "BTCUSDT",
        "baseCoin": "BTC",
        "quoteCoin": "USDT",
        "status": "Trading",
    }
    instrument[field] = value

    ticker = {
        "symbol": "BTCUSDT",
        "turnover24h": "10000000",
        "lastPrice": "50000",
        "bid1Price": "49950",
        "ask1Price": "50050",
    }

    class FakeSession:
        def get_instruments_info(self, **kwargs):
            return {
                "result": {
                    "list": [instrument],
                    "nextPageCursor": "",
                }
            }

        def get_tickers(self, **kwargs):
            return {"result": {"list": [ticker]}}

    monkeypatch.setattr(
        exchange, "session", FakeSession(), raising=False
    )

    result = exchange.get_top_spot_symbols()

    assert result == []
@pytest.mark.parametrize(
    "field,value",
    [
        ("symbol", "ETHUSDT"),
        ("symbol", "BTCUSDC"),
        ("symbol", "BTC"),
        ("symbol", "BTCUSDTX"),
        ("baseCoin", "ETH"),
        ("quoteCoin", "USDC"),
    ],
)
def test_get_top_spot_symbols_skips_mismatched_instrument_symbols(
    monkeypatch, field, value
):
    exchange = Exchange.__new__(Exchange)

    instrument = {
        "symbol": "BTCUSDT",
        "baseCoin": "BTC",
        "quoteCoin": "USDT",
        "status": "Trading",
    }
    instrument[field] = value

    ticker = {
        "symbol": "BTCUSDT",
        "turnover24h": "10000000",
        "lastPrice": "50000",
        "bid1Price": "49950",
        "ask1Price": "50050",
    }

    class FakeSession:
        def get_instruments_info(self, **kwargs):
            return {
                "result": {
                    "list": [instrument],
                    "nextPageCursor": "",
                }
            }

        def get_tickers(self, **kwargs):
            return {"result": {"list": [ticker]}}

    monkeypatch.setattr(
        exchange, "session", FakeSession(), raising=False
    )

    result = exchange.get_top_spot_symbols()

    assert result == []
@pytest.mark.parametrize(
    "status",
    [
        "PreLaunch",
        "Settling",
        "Delivering",
        "Closed",
        "Suspended",
        "Trading",
    ],
)
def test_get_top_spot_symbols_accepts_only_trading_instruments(
    monkeypatch, status
):
    exchange = Exchange.__new__(Exchange)

    instrument = {
        "symbol": "BTCUSDT",
        "baseCoin": "BTC",
        "quoteCoin": "USDT",
        "status": status,
    }

    ticker = {
        "symbol": "BTCUSDT",
        "turnover24h": "10000000",
        "lastPrice": "50000",
        "bid1Price": "49950",
        "ask1Price": "50050",
    }

    class FakeSession:
        def get_instruments_info(self, **kwargs):
            return {
                "result": {
                    "list": [instrument],
                    "nextPageCursor": "",
                }
            }

        def get_tickers(self, **kwargs):
            return {"result": {"list": [ticker]}}

    monkeypatch.setattr(
        exchange, "session", FakeSession(), raising=False
    )

    result = exchange.get_top_spot_symbols()

    if status == "Trading":
        assert len(result) == 1
        assert result[0]["symbol"] == "BTCUSDT"
    else:
        assert result == []
@pytest.mark.parametrize(
    "base_coin",
    [
        "USDC",
        "USDE",
        "DAI",
        "USDD",
    ],
)
def test_get_top_spot_symbols_excludes_stablecoins(
    monkeypatch, base_coin
):
    exchange = Exchange.__new__(Exchange)

    symbol = f"{base_coin}USDT"

    instrument = {
        "symbol": symbol,
        "baseCoin": base_coin,
        "quoteCoin": "USDT",
        "status": "Trading",
    }

    ticker = {
        "symbol": symbol,
        "turnover24h": "10000000",
        "lastPrice": "1",
        "bid1Price": "0.999",
        "ask1Price": "1.001",
    }

    class FakeSession:
        def get_instruments_info(self, **kwargs):
            return {
                "result": {
                    "list": [instrument],
                    "nextPageCursor": "",
                }
            }

        def get_tickers(self, **kwargs):
            return {"result": {"list": [ticker]}}

    monkeypatch.setattr(
        exchange, "session", FakeSession(), raising=False
    )

    result = exchange.get_top_spot_symbols()

    assert result == []
@pytest.mark.parametrize(
    "suffix",
    [
        "2L",
        "2S",
        "3L",
        "3S",
        "5L",
        "5S",
        "UP",
        "DOWN",
        "BULL",
        "BEAR",
    ],
)
def test_get_top_spot_symbols_excludes_leveraged_tokens(
    monkeypatch, suffix
):
    exchange = Exchange.__new__(Exchange)

    base_coin = f"BTC{suffix}"
    symbol = f"{base_coin}USDT"

    instrument = {
        "symbol": symbol,
        "baseCoin": base_coin,
        "quoteCoin": "USDT",
        "status": "Trading",
    }

    ticker = {
        "symbol": symbol,
        "turnover24h": "10000000",
        "lastPrice": "50000",
        "bid1Price": "49950",
        "ask1Price": "50050",
    }

    class FakeSession:
        def get_instruments_info(self, **kwargs):
            return {
                "result": {
                    "list": [instrument],
                    "nextPageCursor": "",
                }
            }

        def get_tickers(self, **kwargs):
            return {"result": {"list": [ticker]}}

    monkeypatch.setattr(
        exchange, "session", FakeSession(), raising=False
    )

    result = exchange.get_top_spot_symbols()

    assert result == []
def test_get_top_spot_symbols_does_not_return_duplicate_symbols(
    monkeypatch,
):
    exchange = Exchange.__new__(Exchange)

    instrument = {
        "symbol": "BTCUSDT",
        "baseCoin": "BTC",
        "quoteCoin": "USDT",
        "status": "Trading",
    }

    ticker = {
        "symbol": "BTCUSDT",
        "turnover24h": "10000000",
        "lastPrice": "50000",
        "bid1Price": "49950",
        "ask1Price": "50050",
    }

    class FakeSession:
        def get_instruments_info(self, **kwargs):
            return {
                "result": {
                    "list": [instrument, instrument.copy()],
                    "nextPageCursor": "",
                }
            }

        def get_tickers(self, **kwargs):
            return {"result": {"list": [ticker]}}

    monkeypatch.setattr(
        exchange, "session", FakeSession(), raising=False
    )

    result = exchange.get_top_spot_symbols()

    symbols = [item["symbol"] for item in result]

    assert symbols.count("BTCUSDT") == 1
@pytest.mark.parametrize(
    ("turnover", "bid", "ask", "expected"),
    [
        ("4000000", "49950", "50050", False),  # Оборот ниже минимума
        ("10000000", "49000", "51000", False),  # Спред выше 0.3%
        ("10000000", "49950", "50050", True),  # Подходящая пара
    ],
)
def test_get_top_spot_symbols_filters_by_turnover_and_spread(
    monkeypatch, turnover, bid, ask, expected
):
    exchange = Exchange.__new__(Exchange)

    instrument = {
        "symbol": "BTCUSDT",
        "baseCoin": "BTC",
        "quoteCoin": "USDT",
        "status": "Trading",
    }

    ticker = {
        "symbol": "BTCUSDT",
        "turnover24h": turnover,
        "lastPrice": "50000",
        "bid1Price": bid,
        "ask1Price": ask,
    }

    class FakeSession:
        def get_instruments_info(self, **kwargs):
            return {
                "result": {
                    "list": [instrument],
                    "nextPageCursor": "",
                }
            }

        def get_tickers(self, **kwargs):
            return {"result": {"list": [ticker]}}

    monkeypatch.setattr(
        exchange, "session", FakeSession(), raising=False
    )

    result = exchange.get_top_spot_symbols()

    assert bool(result) is expected
def test_get_top_spot_symbols_sorts_by_turnover_descending(monkeypatch):
    exchange = Exchange.__new__(Exchange)

    instruments = [
        {
            "symbol": "BTCUSDT",
            "baseCoin": "BTC",
            "quoteCoin": "USDT",
            "status": "Trading",
        },
        {
            "symbol": "ETHUSDT",
            "baseCoin": "ETH",
            "quoteCoin": "USDT",
            "status": "Trading",
        },
        {
            "symbol": "SOLUSDT",
            "baseCoin": "SOL",
            "quoteCoin": "USDT",
            "status": "Trading",
        },
    ]

    tickers = [
        {
            "symbol": "BTCUSDT",
            "turnover24h": "10000000",
            "lastPrice": "50000",
            "bid1Price": "49950",
            "ask1Price": "50050",
        },
        {
            "symbol": "ETHUSDT",
            "turnover24h": "30000000",
            "lastPrice": "3000",
            "bid1Price": "2997",
            "ask1Price": "3003",
        },
        {
            "symbol": "SOLUSDT",
            "turnover24h": "20000000",
            "lastPrice": "100",
            "bid1Price": "99.9",
            "ask1Price": "100.1",
        },
    ]

    class FakeSession:
        def get_instruments_info(self, **kwargs):
            return {
                "result": {
                    "list": instruments,
                    "nextPageCursor": "",
                }
            }

        def get_tickers(self, **kwargs):
            return {"result": {"list": tickers}}

    monkeypatch.setattr(
        exchange, "session", FakeSession(), raising=False
    )

    result = exchange.get_top_spot_symbols()

    assert [item["symbol"] for item in result] == [
        "ETHUSDT",
        "SOLUSDT",
        "BTCUSDT",
    ]
def test_get_top_spot_symbols_respects_limit(monkeypatch):
    exchange = Exchange.__new__(Exchange)

    instruments = []
    tickers = []

    for symbol, base_coin, turnover in [
        ("BTCUSDT", "BTC", "30000000"),
        ("ETHUSDT", "ETH", "20000000"),
        ("SOLUSDT", "SOL", "10000000"),
    ]:
        instruments.append({
            "symbol": symbol,
            "baseCoin": base_coin,
            "quoteCoin": "USDT",
            "status": "Trading",
        })

        tickers.append({
            "symbol": symbol,
            "turnover24h": turnover,
            "lastPrice": "100",
            "bid1Price": "99.9",
            "ask1Price": "100.1",
        })

    class FakeSession:
        def get_instruments_info(self, **kwargs):
            return {
                "result": {
                    "list": instruments,
                    "nextPageCursor": "",
                }
            }

        def get_tickers(self, **kwargs):
            return {"result": {"list": tickers}}

    monkeypatch.setattr(
        exchange, "session", FakeSession(), raising=False
    )

    result = exchange.get_top_spot_symbols(limit=2)

    assert len(result) == 2
    assert [item["symbol"] for item in result] == [
        "BTCUSDT",
        "ETHUSDT",
    ]

def test_get_candles_loads_multiple_pages_and_removes_duplicates(monkeypatch):
    exchange = Exchange.__new__(Exchange)
    requests = []

    class FakeSession:
        def get_kline(self, **kwargs):
            requests.append(kwargs.copy())

            if len(requests) == 1:
                return {
                    "result": {
                        "list": [
                            ["3000", "30", "32", "29", "31", "100", "3100"],
                            ["2000", "20", "22", "19", "21", "100", "2100"],
                        ]
                    }
                }

            return {
                "result": {
                    "list": [
                        ["2000", "20", "22", "19", "21", "100", "2100"],
                        ["1000", "10", "12", "9", "11", "100", "1100"],
                    ]
                }
            }

    monkeypatch.setattr(exchange, "session", FakeSession(), raising=False)

    df = exchange.get_candles("BTCUSDT", limit=3)

    assert len(requests) == 2
    assert len(df) == 3
    assert df["time"].tolist() == [1000, 2000, 3000]
    assert df["time"].is_unique
