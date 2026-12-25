
import math


def calculate_levels(price, signal):
    """Рассчитывает уровни Stop Loss и Take Profit."""

    if isinstance(price, bool):
        raise ValueError("Цена должна быть положительным числом")

    try:
        price = float(price)
    except (TypeError, ValueError, OverflowError):
        raise ValueError("Цена должна быть положительным числом") from None

    if not math.isfinite(price) or price <= 0:
        raise ValueError("Цена должна быть положительным числом")

    if signal not in ("BUY", "SELL", "WAIT"):
        raise ValueError("Неизвестный торговый сигнал")

    if signal == "WAIT":
        return None

    if signal == "BUY":
        stop_loss = price * 0.98
        take_profit = price * 1.04

    else:  # SELL
        stop_loss = price * 1.02
        take_profit = price * 0.96

    if not all(
        math.isfinite(value) and value > 0
        for value in (stop_loss, take_profit)
    ):
        raise ValueError("Некорректные уровни SL или TP")

    risk = abs(price - stop_loss)
    reward = abs(take_profit - price)

    if not math.isfinite(risk) or risk <= 0:
        raise ValueError("Некорректный уровень риска")

    rr = reward / risk

    if not math.isfinite(rr) or rr <= 0:
        raise ValueError("Некорректное соотношение риска и прибыли")

    return {
        "entry": price,
        "sl": stop_loss,
        "tp": take_profit,
        "rr": rr
    }
