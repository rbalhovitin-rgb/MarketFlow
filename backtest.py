
import time

from exchange import Exchange
from indicators import add_ema, add_rsi


# Настройки теста
COINS_LIMIT = 20
MIN_TURNOVER = 5_000_000
MAX_SPREAD_PERCENT = 0.3

CANDLE_LIMIT_1H = 17520
CANDLE_LIMIT_4H = 4380

STOP_LOSS_PERCENT = 0.02
TAKE_PROFIT_PERCENT = 0.04

FEE = 0.001  # 0,1% за покупку и 0,1% за продажу
SLIPPAGE = 0.0005  # 0,05% неблагоприятного проскальзывания на каждую сторону

HORIZONS = [5, 10, 20]

HOUR_MS = 60 * 60 * 1000
FOUR_HOURS_MS = 4 * HOUR_MS


def _infer_candle_interval_ms(df):
    times = sorted({
        int(value)
        for value in df["time"].dropna().tolist()
    })
    differences = [
        right - left
        for left, right in zip(times, times[1:])
        if right > left
    ]
    if not differences:
        return HOUR_MS

    differences.sort()
    middle = len(differences) // 2
    if len(differences) % 2:
        return differences[middle]
    return int((differences[middle - 1] + differences[middle]) / 2)


def remove_unclosed_candles(df, duration_ms):
    if df is None or df.empty:
        return df

    now_ms = int(time.time() * 1000)
    last_start = int(df.iloc[-1]["time"])

    if last_start + duration_ms > now_ms:
        return df.iloc[:-1].copy()

    return df.copy()


def prepare_data(exchange, symbol, interval, duration_ms):
    candle_limit = (
        CANDLE_LIMIT_1H
        if interval == "60"
        else CANDLE_LIMIT_4H
    )

    df = exchange.get_candles(
        symbol=symbol,
        interval=interval,
        limit=candle_limit
    )

    if df is None or len(df) < 100:
        raise ValueError(f"{symbol}: недостаточно свечей")

    df = add_ema(df)
    df = add_rsi(df)

    df = remove_unclosed_candles(df, duration_ms)

    df = df.dropna(
        subset=["EMA20", "EMA50", "RSI"]
    ).copy().reset_index(drop=True)

    if len(df) < 60:
        raise ValueError(f"{symbol}: мало закрытых свечей")

    return df

def add_four_hour_confirmation(df_1h, df_4h):
    hourly = df_1h.copy().reset_index(drop=True)
    four_hour = df_4h.copy()

    hourly["_hourly_order"] = range(len(hourly))

    hourly["available_at"] = hourly["time"] + HOUR_MS
    four_hour["available_at"] = four_hour["time"] + FOUR_HOURS_MS

    four_hour["trend_4h"] = "SIDEWAYS"

    four_hour.loc[
        four_hour["EMA20"] > four_hour["EMA50"],
        "trend_4h"
    ] = "UP"

    four_hour.loc[
        four_hour["EMA20"] < four_hour["EMA50"],
        "trend_4h"
    ] = "DOWN"

    merged = __import__("pandas").merge_asof(
        hourly.sort_values("available_at"),
        four_hour[
            ["available_at", "trend_4h"]
        ].sort_values("available_at"),
        on="available_at",
        direction="backward"
    )

    merged = (
        merged
        .sort_values("_hourly_order")
        .drop(columns=["_hourly_order"])
        .reset_index(drop=True)
    )

    return merged

def find_buy_signals(df):
    buy_1h = (
        (df["EMA20"] > df["EMA50"])
        & (df["RSI"] > 50)
        & (df["RSI"] < 70)
        & (df["close"] > df["EMA20"])
    )

    buy_4h = df["trend_4h"] == "UP"

    return list(df.index[buy_1h & buy_4h])



def simulate_trade(df, signal_index, horizon):
    """
    ?????????????? ??????:
    - ???? ?? ???????? ????????? ????? ? ??????????????? ????????????????;
    - ???? ??? ???? ??????????? ?? ???? ????????;
    - ???? ??? ???? ????????????? ?? ???? ?????;
    - ???? SL ? TP ?????????? ? ????? ?????, ?????? ????????? SL;
    - ???????? ? ??????????????? ??????????? ? ????? ??????.
    """
    entry_index = signal_index + 1
    if entry_index >= len(df):
        return None

    raw_entry = float(df.iloc[entry_index]["open"])
    if raw_entry <= 0:
        return None

    entry_price = raw_entry * (1 + SLIPPAGE)
    stop_price = entry_price * (1 - STOP_LOSS_PERCENT)
    target_price = entry_price * (1 + TAKE_PROFIT_PERCENT)

    requested_last_index = entry_index + horizon - 1
    last_index = min(requested_last_index, len(df) - 1)

    exit_price = None
    exit_reason = None
    exit_index = None

    for index in range(entry_index, last_index + 1):
        candle = df.iloc[index]
        candle_open = float(candle["open"])
        low = float(candle["low"])
        high = float(candle["high"])

        if index > entry_index and candle_open <= stop_price:
            exit_price = candle_open
            exit_reason = "STOP_LOSS_GAP"
            exit_index = index
            break

        if low <= stop_price:
            exit_price = stop_price
            exit_reason = "STOP_LOSS"
            exit_index = index
            break

        if high >= target_price:
            exit_price = target_price
            exit_reason = "TAKE_PROFIT"
            exit_index = index
            break

    if exit_price is None:
        exit_index = last_index
        exit_price = float(df.iloc[exit_index]["close"])
        exit_reason = "TIME_EXIT"

    execution_exit = exit_price * (1 - SLIPPAGE)
    net_return = (
        (execution_exit / entry_price)
        * (1 - FEE)
        * (1 - FEE)
        - 1
    ) * 100

    # ????????? SL/TP ? ??????????? ????????.
    # ???????? ????????? ?????? ??????, ??????? ?? ???????
    # ?????? ??? ?????????? ????????? ?????????.
    truncated = (
        exit_reason == "TIME_EXIT"
        and last_index < requested_last_index
    )

    candle_interval_ms = _infer_candle_interval_ms(df)

    # ?????????? ?????? ?????, ????????????? ?? ????? ??????.
    # ???? ???????? exit-????? ?? ?????? ???????? ? ????????????? ??????.
    mark_prices = []
    for mark_index in range(entry_index, exit_index):
        mark_candle = df.iloc[mark_index]
        mark_prices.append({
            "time": int(mark_candle["time"]) + candle_interval_ms,
            "price": float(mark_candle["close"]),
        })

    return {
        "entry_price": entry_price,
        "exit_price": execution_exit,
        "entry_index": entry_index,
        "exit_index": exit_index,
        "return_percent": net_return,
        "reason": exit_reason,
        "truncated": truncated,
        "mark_prices": mark_prices,
    }


def collect_trades(df, signal_indexes, horizon, symbol):
    """
    Возвращает список завершённых сделок по одной монете.
    Одновременные позиции по одной монете запрещены.
    """

    trades = []
    next_available_entry = 0

    for signal_index in signal_indexes:
        entry_index = signal_index + 1

        if entry_index < next_available_entry:
            continue

        trade = simulate_trade(
            df,
            signal_index,
            horizon
        )

        if trade is None:
            continue

        if trade["truncated"]:
            continue

        trade["symbol"] = symbol
        trade["entry_time"] = int(df.iloc[trade["entry_index"]]["time"])
        trade["exit_time"] = int(df.iloc[trade["exit_index"]]["time"])

        trades.append(trade)

        next_available_entry = trade["exit_index"] + 1

    return trades

def test_horizon(df, signal_indexes, horizon):
    """
    Не допускаем одновременных открытых сделок
    по одной монете.

    Следующая сделка разрешается после фактического
    закрытия предыдущей позиции.
    """

    trades = []
    truncated_trades = 0
    next_available_entry = 0

    for signal_index in signal_indexes:

        entry_index = signal_index + 1

        # Если предыдущая позиция ещё открыта,
        # пропускаем новый сигнал.
        if entry_index < next_available_entry:
            continue

        trade = simulate_trade(
            df,
            signal_index,
            horizon
        )

        if trade is None:
            continue

        if trade["truncated"]:
            truncated_trades += 1
            continue

        trades.append(trade)

        # Следующий вход возможен со следующей свечи
        # после фактического закрытия позиции.
        next_available_entry = trade["exit_index"] + 1

    if not trades:
        return {
            "truncated_trades": truncated_trades,
            "trades": 0,
            "wins": 0,
            "losses": 0,
            "stop_losses": 0,
            "take_profits": 0,
            "time_exits": 0,
            "win_rate": 0,
            "average": 0,
            "total": 0,
            "max_drawdown": 0
        }

    returns = [
        trade["return_percent"]
        for trade in trades
    ]

    wins = sum(value > 0 for value in returns)
    losses = sum(value < 0 for value in returns)

    stop_losses = sum(
        trade["reason"] in ("STOP_LOSS", "STOP_LOSS_GAP")
        for trade in trades
    )

    take_profits = sum(
        trade["reason"] == "TAKE_PROFIT"
        for trade in trades
    )

    time_exits = sum(
        trade["reason"] == "TIME_EXIT"
        for trade in trades
    )

    # Условная кривая капитала:
    # каждая сделка рассчитывается на весь текущий капитал.
    equity = 1.0
    peak = 1.0
    max_drawdown = 0.0

    for value in returns:
        equity *= 1 + value / 100
        peak = max(peak, equity)

        if peak > 0:
            drawdown = (peak - equity) / peak * 100
            max_drawdown = max(max_drawdown, drawdown)

    return {
        "truncated_trades": truncated_trades,
        "trades": len(trades),
        "wins": wins,
        "losses": losses,
        "stop_losses": stop_losses,
        "take_profits": take_profits,
        "time_exits": time_exits,
        "win_rate": wins / len(trades) * 100,
        "average": sum(returns) / len(returns),
        "total": (equity - 1) * 100,
        "max_drawdown": max_drawdown
    }




def backtest_one_coin(exchange, coin):
    symbol = coin["symbol"]

    try:
        df_1h = prepare_data(
            exchange,
            symbol,
            "60",
            HOUR_MS
        )

        df_4h = prepare_data(
            exchange,
            symbol,
            "240",
            FOUR_HOURS_MS
        )

        merged = add_four_hour_confirmation(
            df_1h,
            df_4h
        )

        signal_indexes = find_buy_signals(merged)

        results = {}
        portfolio_trades = {}

        for horizon in HORIZONS:
            portfolio_trades[horizon] = collect_trades(
                df_1h,
                signal_indexes,
                horizon,
                symbol
            )

            results[horizon] = test_horizon(
                df_1h,
                signal_indexes,
                horizon
            )

        return {
            "symbol": symbol,
            "signals": len(signal_indexes),
            "results": results,
            "portfolio_trades": portfolio_trades,
            "status": "OK"
        }

    except Exception as error:
        return {
            "symbol": symbol,
            "signals": 0,
            "results": {},
            "portfolio_trades": {},
            "status": "ERROR",
            "error": str(error)
        }



def run_backtest():
    exchange = Exchange()

    print("\nПолучаем список монет Bybit...")

    coins = exchange.get_top_spot_symbols(
        limit=COINS_LIMIT,
        min_turnover=MIN_TURNOVER,
        max_spread_percent=MAX_SPREAD_PERCENT
    )

    if not coins:
        print("Подходящие монеты не найдены.")
        return []

    print(f"Монет для проверки: {len(coins)}")
    print("Таймфреймы: 1H и 4H")
    print(f"Stop Loss: {STOP_LOSS_PERCENT * 100:.1f}%")
    print(f"Take Profit: {TAKE_PROFIT_PERCENT * 100:.1f}%")
    print(f"Комиссия за сторону: {FEE * 100:.2f}%")
    print(f"Проскальзывание за сторону: {SLIPPAGE * 100:.2f}%")
    print("\nНачинаем тестирование...\n")

    all_results = []

    for number, coin in enumerate(coins, start=1):

        print(
            f"[{number}/{len(coins)}] "
            f"Проверяем {coin['symbol']}..."
        )

        result = backtest_one_coin(exchange, coin)
        all_results.append(result)

        if result["status"] == "OK":
            print(
                f"  Сигналов BUY: {result['signals']}"
            )
        else:
            print(
                f"  Ошибка: {result['error']}"
            )

    return all_results


def print_report(all_results):

    print("\n" + "=" * 105)
    print("ИСТОРИЧЕСКИЙ ТЕСТ: STOP LOSS 2% / TAKE PROFIT 4%")
    print("=" * 105)

    for horizon in HORIZONS:

        print(f"\nСРОК ТЕСТА: {horizon} ЧАСОВ")
        print("-" * 105)

        print(
            f"{'Монета':<12}"
            f"{'Сделки':>8}"
            f"{'Плюс':>8}"
            f"{'Минус':>8}"
            f"{'SL':>7}"
            f"{'TP':>7}"
            f"{'Выход':>8}"
            f"{'Win rate':>11}"
            f"{'Средний %':>12}"
            f"{'Неполные':>10}"
        )

        total_trades = 0
        total_wins = 0
        total_losses = 0
        total_truncated = 0
        weighted_return = 0

        for item in all_results:

            if item["status"] != "OK":
                continue

            data = item["results"][horizon]

            print(
                f"{item['symbol']:<12}"
                f"{data['trades']:>8}"
                f"{data['wins']:>8}"
                f"{data['losses']:>8}"
                f"{data['stop_losses']:>7}"
                f"{data['take_profits']:>7}"
                f"{data['time_exits']:>8}"
                f"{data['win_rate']:>10.2f}%"
                f"{data['average']:>11.3f}%"
                f"{data['truncated_trades']:>10}"
            )

            total_trades += data["trades"]
            total_wins += data["wins"]
            total_losses += data["losses"]
            total_truncated += data["truncated_trades"]

            weighted_return += (
                data["average"] * data["trades"]
            )

        print("-" * 105)

        if total_trades:

            win_rate = total_wins / total_trades * 100
            average = weighted_return / total_trades

            print(
                f"ВСЕГО СДЕЛОК: {total_trades} | "
                f"ПРИБЫЛЬНЫХ: {total_wins} | "
                f"УБЫТОЧНЫХ: {total_losses}"
            )

            print(f"Доля прибыльных сделок: {win_rate:.2f}%")
            print(f"Средняя доходность сделки: {average:.3f}%")
            print(f"Неполных сделок (исключены из статистики): {total_truncated}")

        else:
            print("Нет завершённых сделок.")

    print("\nИсторическая проверка завершена.")
    print("Реальные и виртуальные сделки не совершались.")
    print("Важно: доходность по каждой монете условная; общий портфель из 20 монет здесь не моделируется.")


if __name__ == "__main__":

    try:
        results = run_backtest()
        print_report(results)

    except Exception as error:
        print(f"\nОшибка тестирования: {error}")
