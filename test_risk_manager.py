
import math

import pytest

from risk_manager import calculate_levels


def test_buy_levels():
    result = calculate_levels(100, "BUY")

    assert result["entry"] == 100
    assert result["sl"] == pytest.approx(98)
    assert result["tp"] == pytest.approx(104)
    assert result["rr"] == pytest.approx(2)


def test_sell_levels():
    result = calculate_levels(100, "SELL")

    assert result["entry"] == 100
    assert result["sl"] == pytest.approx(102)
    assert result["tp"] == pytest.approx(96)
    assert result["rr"] == pytest.approx(2)


def test_wait_returns_none():
    assert calculate_levels(100, "WAIT") is None


@pytest.mark.parametrize(
    "price",
    [0, -100, float("nan"), float("inf"), float("-inf"), None, "invalid", True],
)
def test_invalid_price_rejected(price):
    with pytest.raises(ValueError):
        calculate_levels(price, "BUY")


@pytest.mark.parametrize(
    "signal",
    ["UNKNOWN", "buy", "sell", "", None, 123],
)
def test_invalid_signal_rejected(signal):
    with pytest.raises(ValueError):
        calculate_levels(100, signal)


def test_large_price_overflow_rejected():
    with pytest.raises(ValueError):
        calculate_levels(1.79e308, "SELL")


def test_levels_are_finite():
    result = calculate_levels(50000, "BUY")

    assert all(
        math.isfinite(value)
        for value in result.values()
    )


@pytest.mark.parametrize(
    "signal",
    ["BUY", "SELL"],
)
def test_risk_reward_ratio_is_two(signal):
    result = calculate_levels(1000, signal)

    assert result["rr"] == pytest.approx(2.0)
