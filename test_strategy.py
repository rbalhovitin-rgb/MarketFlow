
import pandas as pd
import pytest

from strategy import get_signal, analyze_market


def make_market_data(ema20=110, ema50=100, rsi=60, price=120):
    return pd.DataFrame([{
        "EMA20": ema20,
        "EMA50": ema50,
        "RSI": rsi,
        "close": price,
    }])


@pytest.mark.parametrize(
    "values, expected",
    [
        ((110, 100, 60, 120), "BUY"),
        ((90, 100, 40, 80), "SELL"),
        ((110, 100, 75, 120), "WAIT"),
        ((100, 100, 60, 110), "WAIT"),
        ((110, 100, 60, 100), "WAIT"),
    ],
)
def test_get_signal(values, expected):
    df = make_market_data(*values)
    assert get_signal(df) == expected


@pytest.mark.parametrize(
    "values, expected_score",
    [
        ((110, 100, 60, 120), 100),
        ((110, 100, 40, 120), 75),
        ((90, 100, 60, 80), 25),
        ((100, 100, 40, 100), 0),
    ],
)
def test_analyze_market_score(values, expected_score):
    df = make_market_data(*values)
    score, reasons = analyze_market(df)

    assert score == expected_score
    assert 0 <= score <= 100
    assert len(reasons) == 4


@pytest.mark.parametrize(
    "function",
    [get_signal, analyze_market],
)
def test_empty_dataframe_rejected(function):
    with pytest.raises(ValueError):
        function(pd.DataFrame())


@pytest.mark.parametrize(
    "function",
    [get_signal, analyze_market],
)
def test_missing_columns_rejected(function):
    df = pd.DataFrame([{"close": 100}])

    with pytest.raises(ValueError, match="Отсутствуют столбцы"):
        function(df)


@pytest.mark.parametrize(
    "bad_value",
    [float("nan"), float("inf"), float("-inf"), "invalid"],
)
@pytest.mark.parametrize(
    "column",
    ["EMA20", "EMA50", "RSI", "close"],
)
@pytest.mark.parametrize(
    "function",
    [get_signal, analyze_market],
)
def test_invalid_values_rejected(function, column, bad_value):
    df = make_market_data()

    df[column] = df[column].astype(object)
    df.loc[0, column] = bad_value

    with pytest.raises(ValueError):
        function(df)


@pytest.mark.parametrize(
    "rsi",
    [-1, 101],
)
@pytest.mark.parametrize(
    "function",
    [get_signal, analyze_market],
)
def test_rsi_out_of_range_rejected(function, rsi):
    df = make_market_data(rsi=rsi)

    with pytest.raises(ValueError, match="RSI"):
        function(df)


@pytest.mark.parametrize(
    "column",
    ["EMA20", "EMA50", "close"],
)
@pytest.mark.parametrize(
    "function",
    [get_signal, analyze_market],
)
def test_nonpositive_prices_rejected(function, column):
    df = make_market_data()
    df.loc[0, column] = 0

    with pytest.raises(ValueError):
        function(df)
