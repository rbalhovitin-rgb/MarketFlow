
import math

import pandas as pd


def _get_last_values(df):
    """Проверяет данные последней свечи и возвращает значения индикаторов."""

    if not isinstance(df, pd.DataFrame):
        raise TypeError("Ожидается DataFrame")

    if df.empty:
        raise ValueError("Нет данных для анализа рынка")

    required_columns = ["EMA20", "EMA50", "RSI", "close"]

    missing_columns = [
        column for column in required_columns
        if column not in df.columns
    ]

    if missing_columns:
        raise ValueError(
            f"Отсутствуют столбцы: {', '.join(missing_columns)}"
        )

    last = df.iloc[-1]

    try:
        ema20 = float(last["EMA20"])
        ema50 = float(last["EMA50"])
        rsi = float(last["RSI"])
        price = float(last["close"])
    except (TypeError, ValueError, OverflowError):
        raise ValueError("Некорректные значения рыночных данных") from None

    values = [ema20, ema50, rsi, price]

    if not all(math.isfinite(value) for value in values):
        raise ValueError("Обнаружены некорректные числовые значения")

    if ema20 <= 0 or ema50 <= 0 or price <= 0:
        raise ValueError("Цена и EMA должны быть больше нуля")

    if not 0 <= rsi <= 100:
        raise ValueError("RSI должен находиться в диапазоне от 0 до 100")

    return ema20, ema50, rsi, price


def get_signal(df):
    ema20, ema50, rsi, price = _get_last_values(df)

    if ema20 > ema50 and 50 < rsi < 70 and price > ema20:
        return "BUY"

    if ema20 < ema50 and rsi < 50 and price < ema20:
        return "SELL"

    return "WAIT"


def analyze_market(df):
    """
    Оценка 0–100 показывает количество подтверждений условий BUY.
    Каждая причина выводится независимо от того, выполнено условие или нет.
    """

    ema20, ema50, rsi, price = _get_last_values(df)

    score = 0
    reasons = []

    # Направление тренда
    if ema20 > ema50:
        score += 50
        reasons.append(
            "📈 EMA20 выше EMA50: восходящий тренд (+50)"
        )
    elif ema20 < ema50:
        reasons.append(
            "📉 EMA20 ниже EMA50: нисходящий тренд (+0)"
        )
    else:
        reasons.append(
            "↔️ EMA20 равна EMA50: направление не определено (+0)"
        )

    # Состояние RSI
    if 45 <= rsi <= 65:
        score += 25
        reasons.append(
            f"🟢 RSI {rsi:.2f}: нормальная рабочая зона (+25)"
        )
    elif rsi < 45:
        reasons.append(
            f"🔻 RSI {rsi:.2f}: слабый импульс покупателей (+0)"
        )
    elif rsi < 70:
        reasons.append(
            f"🟡 RSI {rsi:.2f}: повышенный импульс (+0)"
        )
    else:
        reasons.append(
            f"⚠️ RSI {rsi:.2f}: возможный перегрев рынка (+0)"
        )

    # Цена относительно EMA20
    if price > ema20:
        score += 25
        reasons.append(
            "✅ Цена выше EMA20: преимущество покупателей (+25)"
        )
    elif price < ema20:
        reasons.append(
            "🔻 Цена ниже EMA20: преимущество продавцов (+0)"
        )
    else:
        reasons.append(
            "↔️ Цена совпадает с EMA20 (+0)"
        )

    reasons.append(
        f"📊 Итог: {score}/100 баллов подтверждения условий BUY."
    )

    return score, reasons
