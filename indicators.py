
import math

import pandas as pd
from ta.trend import EMAIndicator
from ta.momentum import RSIIndicator


def validate_close_prices(df):
    """Проверяет корректность цен закрытия перед расчётом индикаторов."""

    if not isinstance(df, pd.DataFrame):
        raise TypeError("Ожидается DataFrame")

    if df.empty:
        raise ValueError("Нет данных для расчёта индикаторов")

    if "close" not in df.columns:
        raise ValueError("Отсутствует столбец close")

    try:
        close = pd.to_numeric(df["close"], errors="raise")
    except (TypeError, ValueError):
        raise ValueError("Цены закрытия должны быть числами") from None

    if close.empty:
        raise ValueError("Нет цен закрытия")

    if not all(
        math.isfinite(float(value)) and float(value) > 0
        for value in close
    ):
        raise ValueError("Обнаружены некорректные цены закрытия")

    return close


def add_ema(df):

    close = validate_close_prices(df)

    ema20 = EMAIndicator(
        close=close,
        window=20
    )

    ema50 = EMAIndicator(
        close=close,
        window=50
    )

    df["EMA20"] = ema20.ema_indicator()
    df["EMA50"] = ema50.ema_indicator()

    return df


def add_rsi(df):

    close = validate_close_prices(df)

    rsi = RSIIndicator(
        close=close,
        window=14
    )

    df["RSI"] = rsi.rsi()

    return df


def get_trend(df):

    if df is None or df.empty:
        raise ValueError("Нет данных для определения тренда")

    if "EMA20" not in df.columns or "EMA50" not in df.columns:
        raise ValueError("Отсутствуют EMA20 или EMA50")

    last = df.iloc[-1]

    ema20 = float(last["EMA20"])
    ema50 = float(last["EMA50"])

    if not math.isfinite(ema20) or not math.isfinite(ema50):
        raise ValueError("Некорректные значения EMA")

    if ema20 > ema50:
        return "📈 ВОСХОДЯЩИЙ ТРЕНД"

    elif ema20 < ema50:
        return "📉 НИСХОДЯЩИЙ ТРЕНД"

    else:
        return "➡️ БОКОВИК"
