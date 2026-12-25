import time
from datetime import datetime, timezone

from exchange import Exchange
from backtest import (
    prepare_data,
    add_four_hour_confirmation,
    find_buy_signals,
    test_horizon,
    HOUR_MS,
    FOUR_HOURS_MS
)

COINS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "BNBUSDT"]
HORIZON = 10
TRAIN_RATIO = 0.70


def breakout_signals(df):
    signals = []

    for i in range(20, len(df) - HORIZON - 1):
        previous_high = float(df.iloc[i-20:i]["high"].max())
        current_close = float(df.iloc[i]["close"])
        trend = df.iloc[i]["trend_4h"]

        if trend == "UP" and current_close > previous_high:
            signals.append(i)

    return signals


def show_result(name, result):
    print(
        f"{name:<12} "
        f"Сделок: {result['trades']:>4} | "
        f"Win: {result['win_rate']:>6.2f}% | "
        f"Средняя: {result['average']:>7.3f}% | "
        f"Итог: {result['total']:>8.2f}% | "
        f"Просадка: {result['max_drawdown']:>7.2f}%"
    )


exchange = Exchange()

print("=" * 90)
print("ДВУХЛЕТНИЙ ТЕСТ: ОБЫЧНАЯ СТРАТЕГИЯ И ПРОБОЙ")
print("Горизонт сделки:", HORIZON, "часов")
print("=" * 90)

for symbol in COINS:
    print("\n" + "=" * 90)
    print("МОНЕТА:", symbol)

    try:
        df_1h = prepare_data(exchange, symbol, "60", HOUR_MS)
        df_4h = prepare_data(exchange, symbol, "240", FOUR_HOURS_MS)

        merged = add_four_hour_confirmation(df_1h, df_4h)

        split = int(len(df_1h) * TRAIN_RATIO)

        print("Всего часовых свечей:", len(df_1h))
        print("Обучающая часть:", split)
        print("Проверочная часть:", len(df_1h) - split)

        for period, start, end in [
            ("ПЕРВЫЕ 70%", 0, split),
            ("ПОСЛЕДНИЕ 30%", split, len(df_1h))
        ]:
            part_df = df_1h.iloc[start:end].copy().reset_index(drop=True)
            part_merged = merged.iloc[start:end].copy().reset_index(drop=True)

            current = [
                i for i in find_buy_signals(part_merged)
                if i < len(part_df) - HORIZON - 1
            ]

            breakout = breakout_signals(part_merged)

            current_result = test_horizon(part_df, current, HORIZON)
            breakout_result = test_horizon(part_df, breakout, HORIZON)

            print("\n---", period, "---")
            show_result("Обычная", current_result)
            show_result("Пробой", breakout_result)

        time.sleep(2)

    except Exception as error:
        print("ОШИБКА:", repr(error))

print("\nИССЛЕДОВАНИЕ ЗАВЕРШЕНО")
