import time
import numpy as np
import pandas as pd

from exchange import Exchange
from backtest import (
    prepare_data,
    add_four_hour_confirmation,
    simulate_trade,
    HOUR_MS,
    FOUR_HOURS_MS
)

COINS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "BNBUSDT"]
HORIZON = 10


def get_breakout_signals(df):
    signals = []

    for i in range(20, len(df) - HORIZON - 1):
        previous_high = float(df.iloc[i-20:i]["high"].max())
        current_close = float(df.iloc[i]["close"])

        if (
            df.iloc[i]["trend_4h"] == "UP"
            and current_close > previous_high
        ):
            signals.append(i)

    return signals


def report_group(name, trades):
    if not trades:
        print(f"{name:<22} Сделок: 0")
        return

    returns = [x["return"] for x in trades]

    equity = 1.0
    for value in returns:
        equity *= 1 + value / 100

    print(
        f"{name:<22} "
        f"Сделок: {len(trades):>4} | "
        f"Win: {sum(x > 0 for x in returns) / len(returns) * 100:>6.2f}% | "
        f"Средняя: {np.mean(returns):>7.3f}% | "
        f"Итог: {(equity - 1) * 100:>8.2f}%"
    )


exchange = Exchange()

for symbol in COINS:
    print("\n" + "=" * 95)
    print("МОНЕТА:", symbol)

    try:
        df_1h = prepare_data(exchange, symbol, "60", HOUR_MS)
        df_4h = prepare_data(exchange, symbol, "240", FOUR_HOURS_MS)

        merged = add_four_hour_confirmation(df_1h, df_4h)

        # Доходность и волатильность только по предыдущим свечам.
        merged["return_24h"] = (
            merged["close"].shift(1) /
            merged["close"].shift(25) - 1
        ) * 100

        merged["volatility_24h"] = (
            merged["close"].pct_change().shift(1)
            .rolling(24).std() * 100
        )

        valid_volatility = merged["volatility_24h"].dropna()
        volatility_median = valid_volatility.median()

        signals = get_breakout_signals(merged)

        trades = []
        next_available_entry = 0

        for signal in signals:
            entry_index = signal + 1

            if entry_index < next_available_entry:
                continue

            row = merged.iloc[signal]

            if pd.isna(row["return_24h"]) or pd.isna(row["volatility_24h"]):
                continue

            trade = simulate_trade(df_1h, signal, HORIZON)

            if trade is None:
                continue

            trades.append({
                "return": trade["return_percent"],
                "time": pd.to_datetime(
                    int(row["time"]), unit="ms", utc=True
                ),
                "market": "Рост" if row["return_24h"] > 0 else "Падение",
                "volatility": (
                    "Высокая"
                    if row["volatility_24h"] > volatility_median
                    else "Низкая"
                )
            })

            next_available_entry = trade["exit_index"] + 1

        # Независимо анализируем проверочные последние 30%.
        split = int(len(merged) * 0.70)
        test_trades = [
            trade for trade in trades
            if trade["time"] >= pd.to_datetime(
                int(merged.iloc[split]["time"]),
                unit="ms",
                utc=True
            )
        ]

        print("Всего сделок:", len(trades))
        print("Сделок на последних 30%:", len(test_trades))

        print("\n--- ПРОВЕРОЧНЫЕ 30%: НАПРАВЛЕНИЕ РЫНКА ---")
        for group in ["Рост", "Падение"]:
            report_group(
                group,
                [x for x in test_trades if x["market"] == group]
            )

        print("\n--- ПРОВЕРОЧНЫЕ 30%: ВОЛАТИЛЬНОСТЬ ---")
        for group in ["Низкая", "Высокая"]:
            report_group(
                group,
                [x for x in test_trades if x["volatility"] == group]
            )

        print("\n--- ПРОВЕРОЧНЫЕ 30%: ПО МЕСЯЦАМ ---")
        months = sorted(set(x["time"].strftime("%Y-%m") for x in test_trades))

        for month in months:
            report_group(
                month,
                [
                    x for x in test_trades
                    if x["time"].strftime("%Y-%m") == month
                ]
            )

    except Exception as error:
        print("ОШИБКА:", repr(error))

    time.sleep(2)

print("\nАНАЛИЗ ЗАВЕРШЁН")
