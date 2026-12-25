import pandas as pd
from backtest import add_four_hour_confirmation


def test_four_hour_merge_preserves_hourly_rows_and_order():
    hour_ms = 60 * 60 * 1000

    hourly = pd.DataFrame({
        "time": [i * hour_ms for i in range(12)],
        "open": [100.0] * 12,
        "high": [102.0] * 12,
        "low": [98.0] * 12,
        "close": [101.0] * 12,
    })

    four_hour = pd.DataFrame({
        "time": [0, 16 * hour_ms],
        "EMA20": [110.0, 90.0],
        "EMA50": [100.0, 100.0],
    })

    merged = add_four_hour_confirmation(hourly, four_hour)

    assert len(merged) == len(hourly)
    assert merged["time"].tolist() == hourly["time"].tolist()
    assert merged["time"].is_unique


def test_four_hour_confirmation_is_available_only_after_close():
    hour_ms = 60 * 60 * 1000

    hourly = pd.DataFrame({
        "time": [i * hour_ms for i in range(9)],
        "open": [100.0] * 9,
        "high": [102.0] * 9,
        "low": [98.0] * 9,
        "close": [101.0] * 9,
    })

    four_hour = pd.DataFrame({
        "time": [0],
        "EMA20": [110.0],
        "EMA50": [100.0],
    })

    merged = add_four_hour_confirmation(hourly, four_hour)

    assert pd.isna(merged.iloc[2]["trend_4h"])
    assert merged.iloc[3]["trend_4h"] == "UP"
