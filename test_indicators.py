
import pandas as pd
import pytest

from indicators import add_ema, add_rsi, get_trend


@pytest.fixture
def candles():
    return pd.DataFrame({
        "close": [100 + i * 0.5 for i in range(100)]
    })


def test_add_ema_creates_required_columns(candles):
    result = add_ema(candles)

    assert "EMA20" in result.columns
    assert "EMA50" in result.columns
    assert pd.notna(result.iloc[-1]["EMA20"])
    assert pd.notna(result.iloc[-1]["EMA50"])


def test_add_rsi_creates_required_column(candles):
    result = add_rsi(candles)

    assert "RSI" in result.columns
    assert pd.notna(result.iloc[-1]["RSI"])


def test_rsi_stays_within_valid_range(candles):
    result = add_rsi(candles)

    assert 0 <= result.iloc[-1]["RSI"] <= 100


@pytest.mark.parametrize(
    ("ema20", "ema50", "expected"),
    [
        (110, 100, "📈 ВОСХОДЯЩИЙ ТРЕНД"),
        (90, 100, "📉 НИСХОДЯЩИЙ ТРЕНД"),
        (100, 100, "➡️ БОКОВИК"),
    ]
)
def test_get_trend(candles, ema20, ema50, expected):
    candles["EMA20"] = ema20
    candles["EMA50"] = ema50

    assert get_trend(candles) == expected

@pytest.mark.parametrize(
    "df",
    [
        pd.DataFrame(),
        pd.DataFrame({"open": [100, 101]}),
        pd.DataFrame({"close": []}),
        pd.DataFrame({"close": ["abc", "def"]}),
        pd.DataFrame({"close": [100, float("nan"), 102]}),
        pd.DataFrame({"close": [100, float("inf"), 102]}),
        pd.DataFrame({"close": [100, 0, 102]}),
        pd.DataFrame({"close": [100, -10, 102]}),
    ]
)
def test_add_ema_rejects_invalid_data(df):
    with pytest.raises((ValueError, TypeError, KeyError)):
        add_ema(df)


@pytest.mark.parametrize(
    "df",
    [
        pd.DataFrame(),
        pd.DataFrame({"open": [100, 101]}),
        pd.DataFrame({"close": []}),
        pd.DataFrame({"close": ["abc", "def"]}),
        pd.DataFrame({"close": [100, float("nan"), 102]}),
        pd.DataFrame({"close": [100, float("inf"), 102]}),
        pd.DataFrame({"close": [100, 0, 102]}),
        pd.DataFrame({"close": [100, -10, 102]}),
    ]
)
def test_add_rsi_rejects_invalid_data(df):
    with pytest.raises((ValueError, TypeError, KeyError)):
        add_rsi(df)