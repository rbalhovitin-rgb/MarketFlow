import pytest

import market_stream
from market_stream import MarketStream


def test_market_stream_accepts_valid_ticker():
    stream = MarketStream("BTCUSDT")

    stream._on_message({
        "data": {"symbol": "BTCUSDT", "lastPrice": "50000.5"}
    })

    assert stream.get_latest_price() == 50000.5
    assert stream.is_connected() is True


def test_market_stream_ignores_other_symbols():
    stream = MarketStream("BTCUSDT")

    stream._on_message({
        "data": {"symbol": "ETHUSDT", "lastPrice": "3000"}
    })

    assert stream.get_latest_price() is None


@pytest.mark.parametrize("price", [None, "invalid", "nan", "inf", "0", "-1"])
def test_market_stream_ignores_invalid_prices(price):
    stream = MarketStream("BTCUSDT")

    stream._on_message({
        "data": {"symbol": "BTCUSDT", "lastPrice": price}
    })

    assert stream.get_latest_price() is None


def test_market_stream_accepts_ticker_data_as_list():
    stream = MarketStream("BTCUSDT")

    stream._on_message({
        "data": [{"symbol": "BTCUSDT", "lastPrice": "50123"}]
    })

    assert stream.get_latest_price() == 50123.0


def test_market_stream_rejects_stale_price(monkeypatch):
    stream = MarketStream("BTCUSDT", stale_after=5)
    clock = {"now": 100.0}
    monkeypatch.setattr(market_stream.time, "monotonic", lambda: clock["now"])

    stream._on_message({
        "data": {"symbol": "BTCUSDT", "lastPrice": "50000"}
    })
    assert stream.get_latest_price() == 50000.0

    clock["now"] = 106.0
    assert stream.get_latest_price() is None
    assert stream.is_connected() is False


def test_market_stream_status_reports_reconnect_count_and_thread_state():
    stream = MarketStream("BTCUSDT")
    status = stream.get_status()

    assert status["symbol"] == "BTCUSDT"
    assert status["connected"] is False
    assert status["price"] is None
    assert status["reconnect_count"] == 0
    assert status["thread_alive"] is False


@pytest.mark.parametrize(
    "kwargs",
    [
        {"symbol": ""},
        {"stale_after": 0},
        {"stale_after": float("nan")},
        {"reconnect_delay": -1},
        {"startup_timeout": float("inf")},
    ],
)
def test_market_stream_rejects_invalid_configuration(kwargs):
    with pytest.raises(ValueError):
        MarketStream(**kwargs)


def test_market_stream_start_and_stop_are_safe(monkeypatch):
    stream = MarketStream("BTCUSDT")
    started = []

    class FakeThread:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            self.alive = False

        def start(self):
            self.alive = True
            started.append(self.kwargs)

        def is_alive(self):
            return self.alive

        def join(self, timeout=None):
            self.alive = False

    monkeypatch.setattr(market_stream.threading, "Thread", FakeThread)

    assert stream.start() is True
    assert stream.start() is False
    assert len(started) == 1
    assert stream.stop() is True
