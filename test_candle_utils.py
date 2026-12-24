import pandas as pd
import pytest

from candle_utils import get_closed_candles, validate_candles


def make_candles(times):
    return pd.DataFrame({
        "time": times,
        "open": [100.0] * len(times),
        "high": [110.0] * len(times),
        "low": [90.0] * len(times),
        "close": [105.0] * len(times),
    })


def test_excludes_current_unclosed_hourly_candle():
    now_ms = 10 * 3_600_000 + 30 * 60_000

    df = make_candles([
        8 * 3_600_000,
        9 * 3_600_000,
        10 * 3_600_000,
    ])

    result = get_closed_candles(df, "60", now_ms)

    assert result["time"].tolist() == [
        8 * 3_600_000,
        9 * 3_600_000,
    ]


def test_includes_candle_closed_exactly_at_current_time():
    now_ms = 10 * 3_600_000

    df = make_candles([
        9 * 3_600_000,
        10 * 3_600_000,
    ])

    result = get_closed_candles(df, "60", now_ms)

    assert result["time"].tolist() == [
        9 * 3_600_000,
    ]


def test_excludes_current_unclosed_five_minute_candle():
    now_ms = 10 * 300_000 + 2 * 60_000

    df = make_candles([
        9 * 300_000,
        10 * 300_000,
    ])

    result = get_closed_candles(df, "5", now_ms)

    assert result["time"].tolist() == [
        9 * 300_000,
    ]


def test_raises_error_when_data_is_empty():
    with pytest.raises(ValueError, match="Нет данных"):
        get_closed_candles(pd.DataFrame(), "60", 10_000_000)


def test_raises_error_when_no_candle_is_closed():
    now_ms = 10 * 3_600_000 + 30 * 60_000

    df = make_candles([
        10 * 3_600_000,
    ])

    with pytest.raises(ValueError, match="нет ни одной"):
        get_closed_candles(df, "60", now_ms)


def test_raises_error_when_candles_are_stale():
    now_ms = 10 * 3_600_000 + 30 * 60_000

    df = make_candles([
        7 * 3_600_000,
    ])

    with pytest.raises(ValueError, match="устарели"):
        get_closed_candles(df, "60", now_ms)


def test_accepts_candles_with_one_interval_delay():
    now_ms = 10 * 3_600_000 + 30 * 60_000

    df = make_candles([
        8 * 3_600_000,
    ])

    result = get_closed_candles(df, "60", now_ms)

    assert result["time"].tolist() == [
        8 * 3_600_000,
    ]


def test_raises_error_for_unknown_interval():
    df = make_candles([1_000_000])

    with pytest.raises(ValueError, match="Неизвестный интервал"):
        get_closed_candles(df, "10", 10_000_000)

def test_validate_candles_accepts_correct_data():
    df = make_candles([
        8 * 3_600_000,
        9 * 3_600_000,
        10 * 3_600_000,
    ])

    result = validate_candles(df, "60")

    assert len(result) == 3


def test_validate_candles_rejects_duplicate_timestamps():
    df = make_candles([
        8 * 3_600_000,
        8 * 3_600_000,
    ])

    with pytest.raises(ValueError, match="повторяющиеся"):
        validate_candles(df, "60")


def test_validate_candles_rejects_wrong_order():
    df = make_candles([
        9 * 3_600_000,
        8 * 3_600_000,
    ])

    with pytest.raises(ValueError, match="неправильном порядке"):
        validate_candles(df, "60")


def test_validate_candles_rejects_missing_candles():
    df = make_candles([
        8 * 3_600_000,
        10 * 3_600_000,
    ])

    with pytest.raises(ValueError, match="пропуски"):
        validate_candles(df, "60")


def test_validate_candles_rejects_invalid_high():
    df = make_candles([
        8 * 3_600_000,
    ])

    df.loc[0, "high"] = 80.0

    with pytest.raises(ValueError, match="максимальная цена high"):
        validate_candles(df, "60")


def test_validate_candles_rejects_invalid_low():
    df = make_candles([8 * 3_600_000])
    df.loc[0, "high"] = 120.0
    df.loc[0, "low"] = 115.0

    with pytest.raises(ValueError, match="минимальная цена low"):
        validate_candles(df, "60")


@pytest.mark.parametrize("price", [0, -10])
def test_validate_candles_rejects_non_positive_prices(price):
    df = make_candles([8 * 3_600_000])
    df.loc[0, "close"] = price

    with pytest.raises(ValueError, match="цена меньше или равная нулю"):
        validate_candles(df, "60")


@pytest.mark.parametrize("price", [float("nan"), float("inf")])
def test_validate_candles_rejects_non_finite_prices(price):
    df = make_candles([8 * 3_600_000])
    df.loc[0, "close"] = price

    with pytest.raises(ValueError, match="некорректные значения"):
        validate_candles(df, "60")


def test_validate_candles_rejects_missing_required_column():
    df = make_candles([8 * 3_600_000])
    df = df.drop(columns=["close"])

    with pytest.raises(ValueError, match="Отсутствуют обязательные столбцы"):
        validate_candles(df, "60")
