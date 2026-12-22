
import numpy as np
import pandas as pd


# Продолжительность свечей в миллисекундах.
INTERVALS = {
    "1": 60_000,
    "3": 180_000,
    "5": 300_000,
    "15": 900_000,
    "30": 1_800_000,
    "60": 3_600_000,
    "120": 7_200_000,
    "240": 14_400_000,
    "360": 21_600_000,
    "720": 43_200_000,
    "D": 86_400_000,
    "W": 604_800_000,
}


def validate_candles(df, interval):
    """
    Проверяет целостность и корректность рыночных свечей.

    Проверяет:
    - наличие необходимых столбцов;
    - корректность временных меток;
    - отсутствие дубликатов;
    - правильный порядок свечей;
    - корректность OHLC;
    - корректность объёмов.

    Пропуски между свечами допускаются.
    Возвращает проверенную копию DataFrame.
    """

    if df is None or df.empty:
        raise ValueError("Нет данных для проверки свечей.")

    if interval not in INTERVALS:
        raise ValueError(f"Неизвестный интервал свечей: {interval}")

    required_columns = [
        "time",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "turnover",
    ]

    missing_columns = [
        column for column in required_columns
        if column not in df.columns
    ]

    if missing_columns:
        raise ValueError(
            f"Отсутствуют обязательные столбцы: {missing_columns}"
        )

    candles = df.copy()

    # Проверяем временные метки.
    candles["time"] = pd.to_numeric(
        candles["time"],
        errors="raise"
    )

    if not np.isfinite(candles["time"]).all():
        raise ValueError(
            "Временные метки содержат некорректные значения."
        )

    if (candles["time"] % 1 != 0).any():
        raise ValueError(
            "Временные метки должны быть целыми числами."
        )

    candles["time"] = candles["time"].astype("int64")

    # Проверяем порядок и отсутствие дубликатов.
    time_differences = candles["time"].diff().dropna()

    if (time_differences == 0).any():
        raise ValueError("Обнаружены повторяющиеся свечи.")

    if (time_differences < 0).any():
        raise ValueError(
            "Свечи расположены в неправильном порядке."
        )

    # Проверяем цены.
    price_columns = ["open", "high", "low", "close"]

    for column in price_columns:
        candles[column] = pd.to_numeric(
            candles[column],
            errors="raise"
        )

        if not np.isfinite(candles[column]).all():
            raise ValueError(
                f"Столбец {column} содержит некорректные значения."
            )

        if (candles[column] <= 0).any():
            raise ValueError(
                f"В столбце {column} обнаружена цена "
                "меньше или равная нулю."
            )

    # Максимальная цена не может быть ниже остальных цен свечи.
    if (
        candles["high"]
        < candles[["open", "close", "low"]].max(axis=1)
    ).any():
        raise ValueError(
            "Обнаружена некорректная максимальная цена high."
        )

    # Минимальная цена не может быть выше остальных цен свечи.
    if (
        candles["low"]
        > candles[["open", "close", "high"]].min(axis=1)
    ).any():
        raise ValueError(
            "Обнаружена некорректная минимальная цена low."
        )

    # Проверяем объёмы торгов.
    volume_columns = ["volume", "turnover"]

    for column in volume_columns:
        candles[column] = pd.to_numeric(
            candles[column],
            errors="raise"
        )

        if not np.isfinite(candles[column]).all():
            raise ValueError(
                f"Столбец {column} содержит некорректные значения."
            )

        if (candles[column] < 0).any():
            raise ValueError(
                f"В столбце {column} обнаружен отрицательный объём."
            )

    return candles


def get_closed_candles(df, interval, now_ms=None):
    """
    Возвращает только полностью закрытые и проверенные свечи.

    Незакрытая текущая свеча исключается.
    Допускается пропуск отдельных свечей.
    Устаревшие данные не допускаются.
    """

    candles = validate_candles(df, interval)

    if now_ms is None:
        now_ms = pd.Timestamp.now(tz="UTC").timestamp() * 1000

    now_ms = float(now_ms)

    if not np.isfinite(now_ms) or now_ms <= 0:
        raise ValueError(
            "Некорректное текущее время для проверки свечей."
        )

    now_ms = int(now_ms)
    interval_ms = INTERVALS[interval]

    # Свеча закрыта, если время её начала + интервал
    # не превышает текущее время.
    closed = candles[
        candles["time"] + interval_ms <= now_ms
    ].copy()

    if closed.empty:
        raise ValueError(
            "Пока нет ни одной полностью закрытой свечи."
        )

    # Начало текущего интервала UTC.
    current_interval_start = (
        now_ms // interval_ms
    ) * interval_ms

    # Ожидаемое начало последней закрытой свечи.
    expected_last_closed = (
        current_interval_start - interval_ms
    )

    # Допускаем задержку не более одного дополнительного интервала.
    oldest_allowed = expected_last_closed - interval_ms

    latest_candle_time = int(closed.iloc[-1]["time"])

    if latest_candle_time < oldest_allowed:
        raise ValueError(
            "Данные Bybit устарели: "
            f"последняя закрытая свеча началась в "
            f"{latest_candle_time}."
        )

    return closed.reset_index(drop=True)
