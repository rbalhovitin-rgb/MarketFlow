
def get_signal(df):
    last = df.iloc[-1]

    ema20 = float(last["EMA20"])
    ema50 = float(last["EMA50"])
    rsi = float(last["RSI"])
    price = float(last["close"])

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
    last = df.iloc[-1]

    ema20 = float(last["EMA20"])
    ema50 = float(last["EMA50"])
    rsi = float(last["RSI"])
    price = float(last["close"])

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
