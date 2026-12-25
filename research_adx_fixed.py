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
ADX_LEVELS = [0, 15, 20, 25, 30, 35]
HORIZON = 10

INITIAL_TRAIN = 0.50
TEST_SIZE = 0.10
MIN_TRAIN_TRADES = 20


def calculate_adx(df, period=14):
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    close = df["close"].astype(float)

    up_move = high.diff()
    down_move = -low.diff()

    plus_dm = pd.Series(
        np.where(
            (up_move > down_move) & (up_move > 0),
            up_move,
            0.0
        ),
        index=df.index
    )

    minus_dm = pd.Series(
        np.where(
            (down_move > up_move) & (down_move > 0),
            down_move,
            0.0
        ),
        index=df.index
    )

    tr = pd.concat([
        high - low,
        (high - close.shift()).abs(),
        (low - close.shift()).abs()
    ], axis=1).max(axis=1)

    atr = tr.ewm(
        alpha=1 / period,
        adjust=False,
        min_periods=period
    ).mean()

    plus_di = (
        100 * plus_dm.ewm(
            alpha=1 / period,
            adjust=False,
            min_periods=period
        ).mean() / atr
    )

    minus_di = (
        100 * minus_dm.ewm(
            alpha=1 / period,
            adjust=False,
            min_periods=period
        ).mean() / atr
    )

    denominator = (plus_di + minus_di).replace(0, np.nan)
    dx = 100 * (plus_di - minus_di).abs() / denominator

    return dx.ewm(
        alpha=1 / period,
        adjust=False,
        min_periods=period
    ).mean()


def evaluate(df, merged, adx, start, end, min_adx):
    trades = []
    next_entry = start

    for i in range(
        max(20, start),
        min(end, len(merged) - HORIZON - 1)
    ):
        previous_high = float(df.iloc[i-20:i]["high"].max())
        current_close = float(df.iloc[i]["close"])

        if current_close <= previous_high:
            continue

        if merged.iloc[i]["trend_4h"] != "UP":
            continue

        current_adx = adx.iloc[i]

        if pd.isna(current_adx) or current_adx < min_adx:
            continue

        if i + 1 < next_entry:
            continue

        trade = simulate_trade(df, i, HORIZON)

        if trade is None or trade["exit_index"] >= end:
            continue

        trades.append(trade["return_percent"])
        next_entry = trade["exit_index"] + 1

    if not trades:
        return {
            "count": 0,
            "win": 0.0,
            "avg": 0.0,
            "total": 0.0,
            "returns": []
        }

    equity = 1.0

    for result in trades:
        equity *= 1 + result / 100

    return {
        "count": len(trades),
        "win": sum(x > 0 for x in trades) / len(trades) * 100,
        "avg": float(np.mean(trades)),
        "total": (equity - 1) * 100,
        "returns": trades
    }


def main():
    exchange = Exchange()

    for symbol in COINS:
        print("\n" + "=" * 105)
        print("МОНЕТА:", symbol)

        try:
            df = prepare_data(exchange, symbol, "60", HOUR_MS)
            df4 = prepare_data(exchange, symbol, "240", FOUR_HOURS_MS)

            merged = add_four_hour_confirmation(df, df4)
            adx = calculate_adx(df)

            size = len(merged)
            initial_end = int(size * INITIAL_TRAIN)
            test_length = int(size * TEST_SIZE)

            all_test_returns = []
            selected_levels = []

            print("Всего свечей:", size)
            print(
                "\nПЕРИОД | ADX | TRAIN СДЕЛКИ | TRAIN СРЕДНЯЯ"
                " | TEST СДЕЛКИ | TEST СРЕДНЯЯ | TEST ИТОГ"
            )
            print("-" * 105)

            fold = 0
            train_end = initial_end

            while train_end + test_length <= size:
                fold += 1
                test_end = min(train_end + test_length, size)

                candidates = []

                for level in ADX_LEVELS:
                    result = evaluate(
                        df, merged, adx, 20, train_end, level
                    )

                    if result["count"] >= MIN_TRAIN_TRADES:
                        candidates.append((level, result))

                if not candidates:
                    print(f"{fold:>3} | НЕДОСТАТОЧНО СДЕЛОК")
                    train_end += test_length
                    continue

                best_level, best_train = max(
                    candidates,
                    key=lambda item: item[1]["avg"]
                )

                test = evaluate(
                    df, merged, adx, train_end, test_end, best_level
                )

                selected_levels.append(best_level)
                all_test_returns.extend(test["returns"])

                print(
                    f"{fold:>3} | "
                    f"{best_level:>3} | "
                    f"{best_train['count']:>5} | "
                    f"{best_train['avg']:>8.3f}% | "
                    f"{test['count']:>5} | "
                    f"{test['avg']:>8.3f}% | "
                    f"{test['total']:>8.2f}%"
                )

                train_end += test_length

            print("\n--- ОБЩИЙ РЕЗУЛЬТАТ TEST ---")

            if all_test_returns:
                equity = 1.0

                for result in all_test_returns:
                    equity *= 1 + result / 100

                print("Всего сделок:", len(all_test_returns))
                print(
                    "Win Rate:",
                    round(
                        sum(x > 0 for x in all_test_returns)
                        / len(all_test_returns) * 100, 2
                    ),
                    "%"
                )
                print(
                    "Средняя сделка:",
                    round(np.mean(all_test_returns), 3),
                    "%"
                )
                print("Итог:", round((equity - 1) * 100, 2), "%")
                print("Выбранные уровни ADX:", selected_levels)
            else:
                print("Нет проверочных сделок")

        except Exception as error:
            print("ОШИБКА:", repr(error))

        time.sleep(1)

    print("\nИСПРАВЛЕННЫЙ ТЕСТ ADX ЗАВЕРШЁН")


if __name__ == "__main__":
    main()
