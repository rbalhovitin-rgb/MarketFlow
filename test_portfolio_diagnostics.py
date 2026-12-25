import pandas as pd
import pytest

from portfolio_diagnostics import (
    common_calendar_bounds,
    convert_trade,
    monthly_returns,
)


def test_common_calendar_uses_intersection_and_one_split():
    hour = 60 * 60 * 1000
    frames = [
        pd.DataFrame({"time": [0, hour, 2 * hour, 3 * hour, 4 * hour]}),
        pd.DataFrame({"time": [hour, 2 * hour, 3 * hour, 4 * hour, 5 * hour]}),
        pd.DataFrame({"time": [0, hour, 2 * hour, 3 * hour, 4 * hour]}),
    ]

    start, split, end = common_calendar_bounds(frames)

    assert start == hour
    assert end == 4 * hour
    assert split == 3 * hour
    assert split % hour == 0


def test_common_calendar_rejects_empty_intersection():
    frames = [
        pd.DataFrame({"time": [100, 200]}),
        pd.DataFrame({"time": [300, 400]}),
    ]

    with pytest.raises(ValueError):
        common_calendar_bounds(frames)


def test_common_calendar_rejects_invalid_fraction():
    frame = pd.DataFrame({"time": [100, 200, 300]})

    with pytest.raises(ValueError):
        common_calendar_bounds([frame], train_fraction=1.0)


def test_convert_trade_preserves_prices_marks_and_return():
    raw = {
        "entry_time": 100,
        "exit_time": 300,
        "entry_price": 101.0,
        "mark_prices": [{"time": 200, "price": 99.0}],
        "return_pct": -1.5,
        "reason": "SL",
    }

    result = convert_trade("BTCUSDT", raw)

    assert result["symbol"] == "BTCUSDT"
    assert result["entry_time"] == 100
    assert result["exit_time"] == 300
    assert result["entry_price"] == 101.0
    assert result["mark_prices"] == [{"time": 200, "price": 99.0}]
    assert result["return_percent"] == -1.5


def test_monthly_returns_uses_last_equity_of_each_month():
    curve = [
        {"time": None, "equity": 10000.0},
        {"time": 1769817600000, "equity": 10100.0},
        {"time": 1769904000000, "equity": 10200.0},
    ]

    result = monthly_returns(curve, 10000.0)

    assert len(result) == 2
    assert result[0][1] == pytest.approx(10100.0)
    assert result[0][2] is None
    assert result[1][1] == pytest.approx(10200.0)
    assert result[1][2] == pytest.approx((10200.0 / 10100.0 - 1) * 100)

def test_common_calendar_split_is_aligned_to_hour():
    hour = 60 * 60 * 1000
    frame = pd.DataFrame({
        "time": [0, hour, 2 * hour, 3 * hour, 4 * hour, 5 * hour]
    })

    start, split, end = common_calendar_bounds([frame])

    assert split % hour == 0
    assert start < split < end
