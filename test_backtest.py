import pandas as pd
import pytest

import backtest
from backtest import simulate_trade, add_four_hour_confirmation


def make_candles(rows):
    return pd.DataFrame(rows)


def test_entry_on_next_candle():
    df = make_candles([
        {"time": 0, "open": 100, "high": 101, "low": 99, "close": 100},
        {"time": 1, "open": 110, "high": 111, "low": 109, "close": 110},
    ])
    trade = simulate_trade(df, 0, 1)
    assert trade is not None
    assert trade["entry_index"] == 1
    assert trade["entry_price"] == pytest.approx(110 * 1.0005)


def test_stop_loss_when_stop_and_target_hit_same_candle():
    df = make_candles([
        {"time": 0, "open": 100, "high": 101, "low": 99, "close": 100},
        {"time": 1, "open": 100, "high": 105, "low": 95, "close": 101},
    ])
    trade = simulate_trade(df, 0, 1)
    assert trade["reason"] == "STOP_LOSS"


def test_stop_loss_gap_uses_candle_open():
    df = make_candles([
        {"time": 0, "open": 100, "high": 101, "low": 99, "close": 100},
        {"time": 1, "open": 100, "high": 101, "low": 99, "close": 100},
        {"time": 2, "open": 97, "high": 98, "low": 96, "close": 97},
    ])
    trade = simulate_trade(df, 0, 2)
    assert trade["reason"] == "STOP_LOSS_GAP"
    assert trade["exit_index"] == 2


def test_no_entry_without_next_candle():
    df = make_candles([
        {"time": 0, "open": 100, "high": 101, "low": 99, "close": 100},
    ])
    assert simulate_trade(df, 0, 1) is None


def test_four_hour_confirmation_does_not_use_unclosed_candle():
    hourly = pd.DataFrame({
        "time": [0, 3600000, 7200000, 10800000, 14400000],
        "open": [100] * 5,
        "high": [101] * 5,
        "low": [99] * 5,
        "close": [100] * 5,
        "EMA20": [110] * 5,
        "EMA50": [100] * 5,
        "RSI": [55] * 5,
    })

    four_hour = pd.DataFrame({
        "time": [0, 14400000],
        "open": [100, 100],
        "high": [101, 101],
        "low": [99, 99],
        "close": [100, 100],
        "EMA20": [90, 110],
        "EMA50": [100, 100],
        "RSI": [45, 55],
    })

    result = add_four_hour_confirmation(hourly, four_hour)

    assert pd.isna(result.loc[0, "trend_4h"])
    assert result.loc[3, "trend_4h"] == "DOWN"
    assert result.loc[4, "trend_4h"] == "DOWN"


def test_horizon_does_not_open_overlapping_trades():
    df = pd.DataFrame([
        {"time": i, "open": 100, "high": 101, "low": 99, "close": 100}
        for i in range(10)
    ])
    result = backtest.test_horizon(df, [0, 1, 2, 3], 3)
    assert result["trades"] == 2


def test_last_available_candle_closes_trade():
    df = make_candles([
        {"time": 0, "open": 100, "high": 101, "low": 99, "close": 100},
        {"time": 1, "open": 100, "high": 101, "low": 99, "close": 100},
    ])
    trade = simulate_trade(df, 0, 10)
    assert trade["reason"] == "TIME_EXIT"
    assert trade["exit_index"] == 1


backtest.test_horizon.__test__ = False

def test_horizon_excludes_truncated_trades():
    df = make_candles([
        {"time": 0, "open": 100, "high": 101, "low": 99, "close": 100},
        {"time": 1, "open": 100, "high": 101, "low": 99, "close": 100},
    ])

    result = backtest.test_horizon(df, [0], 10)

    assert result["trades"] == 0
    assert result["truncated_trades"] == 1
    assert result["total"] == 0


def test_horizon_counts_stop_loss_gaps():
    df = make_candles([
        {"time": 0, "open": 100, "high": 101, "low": 99, "close": 100},
        {"time": 1, "open": 100, "high": 101, "low": 99, "close": 100},
        {"time": 2, "open": 97, "high": 98, "low": 96, "close": 97},
    ])

    result = backtest.test_horizon(df, [0], 2)

    assert result["trades"] == 1
    assert result["stop_losses"] == 1

def test_entry_candle_is_not_stop_loss_gap(monkeypatch):
    monkeypatch.setattr(backtest, "STOP_LOSS_PERCENT", 0.0001)

    df = make_candles([
        {"time": 0, "open": 100, "high": 101, "low": 99, "close": 100},
        {"time": 1, "open": 100, "high": 101, "low": 99, "close": 100},
    ])

    trade = simulate_trade(df, 0, 1)

    assert trade["reason"] == "STOP_LOSS"
    assert trade["exit_index"] == 1
def test_early_stop_loss_is_not_truncated():
    df = make_candles([
        {"time": 0, "open": 100, "high": 101, "low": 99, "close": 100},
        {"time": 1, "open": 100, "high": 101, "low": 97, "close": 98},
    ])

    trade = simulate_trade(df, 0, 10)

    assert trade["reason"] == "STOP_LOSS"
    assert trade["truncated"] is False


def test_early_take_profit_is_not_truncated():
    df = make_candles([
        {"time": 0, "open": 100, "high": 101, "low": 99, "close": 100},
        {"time": 1, "open": 100, "high": 105, "low": 99, "close": 104},
    ])

    trade = simulate_trade(df, 0, 10)

    assert trade["reason"] == "TAKE_PROFIT"
    assert trade["truncated"] is False


def test_exit_candle_close_is_not_used_as_mark_price():
    df = make_candles([
        {"time": 0, "open": 100, "high": 101, "low": 99, "close": 100},
        {"time": 3600000, "open": 100, "high": 101, "low": 99, "close": 90},
        {"time": 7200000, "open": 100, "high": 101, "low": 99, "close": 110},
    ])

    result = simulate_trade(df, 0, 2)

    assert result["reason"] == "TIME_EXIT"
    assert result["mark_prices"] == [
        {"time": 7200000, "price": 90.0}
    ]
