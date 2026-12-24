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


def get_closed_candles(df, interval, now_ms=None):
    """
    Возвращает только полностью закрытые свечи.

    interval — интервал Bybit, например "5" или "60".
    now_ms — текущее время в миллисекундах.
    Если now_ms не передан, используется системное время.

    Вызывает ValueError, если данных нет или они устарели.
    """

    if df is None or df.empty:
        raise ValueError("Нет данных для проверки свечей.")

    if interval not in INTERVALS:
        raise ValueError(f"Неизвестный интервал свечей: {interval}")

    if "time" not in df.columns:
        raise ValueError("В таблице свечей отсутствует столбец time.")

    interval_ms = INTERVALS[interval]

    if now_ms is None:
        now_ms = pd.Timestamp.now(tz="UTC").timestamp() * 1000

    now_ms = int(now_ms)

    candles = df.copy()
    candles["time"] = pd.to_numeric(candles["time"], errors="raise").astype("int64")

    # Свеча закрыта, если её время начала + длительность
    # не превышает текущее время.
    closed = candles[
        candles["time"] + interval_ms <= now_ms
    ].copy()

    if closed.empty:
        raise ValueError("Пока нет ни одной полностью закрытой свечи.")

    # Начало текущего интервала UTC.
    current_interval_start = (now_ms // interval_ms) * interval_ms

    # Ожидаемое начало последней закрытой свечи.
    expected_last_closed = current_interval_start - interval_ms

    # Допускаем задержку не более одного дополнительного интервала.
    oldest_allowed = expected_last_closed - interval_ms

    latest_candle_time = int(closed.iloc[-1]["time"])

    if latest_candle_time < oldest_allowed:
        raise ValueError(
            "Данные Bybit устарели: "
            f"последняя закрытая свеча началась в {latest_candle_time}."
        )

    return closed.reset_index(drop=True)